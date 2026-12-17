"""Loja pública (WEB-001, ADR-0044): leitura sem login, isolada pela RLS da empresa do `slug`.

A empresa é achada pelo `slug` com a leitura de sistema (só a tabela `tenants`); depois disso o
contexto de RLS fica preso a ela, sem usuário. Nada aqui grava no banco.
"""

import uuid
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal
from typing import Any

from sqlalchemy import ColumnElement, and_, func, literal, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.brand import service as brand_service
from sysordem_api.brand.models import BrandVersion
from sysordem_api.brand.schemas import BrandTokens
from sysordem_api.catalog.listing import (
    decode_cursor,
    encode_cursor,
    grade_order,
    like_pattern,
    variant_options,
)
from sysordem_api.catalog.models import (
    Attribute,
    AttributeValue,
    Category,
    Product,
    ProductAttribute,
    Variant,
    VariantValue,
)
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.pricing import service as pricing
from sysordem_api.pricing.schemas import QuoteIn, QuoteItemIn
from sysordem_api.stock.models import Balance, Reservation, ReservationItem, Warehouse
from sysordem_api.storage import FileStorage
from sysordem_api.storefront.schemas import (
    CartLineOption,
    CartLineOut,
    CartQuoteIn,
    CartQuoteOut,
    StoreCategory,
    StoreCheckout,
    StoreOptionGroup,
    StoreOptionValue,
    StoreOut,
    StoreProduct,
    StoreProductCard,
    StoreProductPage,
    StoreSwatch,
    StoreVariant,
    StoreVariantOption,
)
from sysordem_api.tenants.models import Tenant

ATIVO = "ativo"
ZERO = Decimal("0")
MAX_SWATCHES = 8
_BRAND_PREFIX = "/api/v1/brand/assets/"
_ASSET_FIELDS = ("logo_light_id", "logo_dark_id", "logo_mono_id", "icon_square_id")


class StoreError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


_LOJA_404 = StoreError(404, "loja_nao_encontrada", "Loja não encontrada.")
_PRODUTO_404 = StoreError(404, "produto_nao_encontrado", "Produto não encontrado.")
_IMAGEM_404 = StoreError(404, "imagem_nao_encontrada", "Imagem não encontrada.")
_CURSOR = StoreError(422, "cursor_invalido", "Página inválida. Volte ao início da lista.")


# ---------- a loja ----------


async def open_store(db: AsyncSession, slug: str) -> Tenant:
    """A empresa do endereço, com a RLS presa a ela. Suspensa = fora do ar (ADR-0040 §5)."""
    await set_rls_context(db, None, None)
    await db.execute(text("SELECT set_config('app.rotina_sistema', 'on', true)"))
    tenant: Tenant | None = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    await db.execute(text("SELECT set_config('app.rotina_sistema', '', true)"))
    if tenant is None or tenant.status == "SUSPENDED":
        raise _LOJA_404
    await set_rls_context(db, None, tenant.id)
    return tenant


def _public_url(url: str | None, slug: str) -> str | None:
    if url is None or not url.startswith(_BRAND_PREFIX):
        return None
    return f"/api/v1/storefront/{slug}/assets/{url[len(_BRAND_PREFIX) :]}"


async def store_out(db: AsyncSession, tenant: Tenant) -> StoreOut:
    tokens = await brand_service.published_tokens(db, tenant)
    public = tokens.model_copy(
        update={
            f: _public_url(getattr(tokens, f), tenant.slug)
            for f in ("logo_light_url", "logo_dark_url", "logo_mono_url", "icon_square_url")
        }
    )
    visible = select(Product.category_id).where(*_visible_product(tenant.id)).distinct()
    rows = (
        await db.execute(
            select(Category.id, Category.name)
            .where(Category.tenant_id == tenant.id, Category.id.in_(visible))
            .order_by(func.lower(Category.name), Category.id)
        )
    ).all()
    return StoreOut(
        slug=tenant.slug,
        name=tenant.name,
        brand=BrandTokens.model_validate(public.model_dump()),
        categories=[StoreCategory(id=i, name=n) for i, n in rows],
        whatsapp=None,  # WEB-002: ligado na implementação (ADR-0045)
        checkout=StoreCheckout(pix=False, sandbox=False),
    )


# ---------- disponibilidade ----------


async def _warehouse_id(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID | None:
    """O depósito principal, sem criá-lo (a loja só lê)."""
    found: uuid.UUID | None = await db.scalar(
        select(Warehouse.id).where(Warehouse.tenant_id == tenant_id, Warehouse.is_default)
    )
    return found


def _available(tenant_id: uuid.UUID, warehouse_id: uuid.UUID | None) -> ColumnElement[Any]:
    """Saldo do principal menos reservas válidas, por variante (correlacionado a `Variant`)."""
    if warehouse_id is None:
        return literal(ZERO)
    on_hand = (
        select(Balance.on_hand)
        .where(Balance.warehouse_id == warehouse_id, Balance.variant_id == Variant.id)
        .correlate(Variant)
        .scalar_subquery()
    )
    reserved = (
        select(func.sum(ReservationItem.quantity))
        .join(Reservation, Reservation.id == ReservationItem.reservation_id)
        .where(
            Reservation.tenant_id == tenant_id,
            Reservation.status == "ativa",
            Reservation.expires_at > utcnow(),
            Reservation.warehouse_id == warehouse_id,
            ReservationItem.variant_id == Variant.id,
        )
        .correlate(Variant)
        .scalar_subquery()
    )
    return func.coalesce(on_hand, ZERO) - func.coalesce(reserved, ZERO)


def _visible_variant(tenant_id: uuid.UUID) -> list[ColumnElement[bool]]:
    return [Variant.tenant_id == tenant_id, Variant.status == ATIVO, Product.status == ATIVO]


def _visible_product(tenant_id: uuid.UUID) -> list[ColumnElement[bool]]:
    """Produto ativo com ao menos uma variante ativa."""
    has_variant = (
        select(Variant.id)
        .where(
            Variant.tenant_id == tenant_id,
            Variant.product_id == Product.id,
            Variant.status == ATIVO,
        )
        .correlate(Product)
        .exists()
    )
    return [Product.tenant_id == tenant_id, Product.status == ATIVO, has_variant]


# ---------- vitrine ----------


async def list_products(
    db: AsyncSession,
    tenant: Tenant,
    *,
    q: str | None,
    category_id: uuid.UUID | None,
    limit: int,
    cursor: str | None,
) -> StoreProductPage:
    warehouse_id = await _warehouse_id(db, tenant.id)
    available = _available(tenant.id, warehouse_id)
    name_key = func.lower(Product.name)
    query = (
        select(
            Product.id,
            Product.code,
            Product.name,
            Product.category_id,
            func.min(Variant.price),
            func.max(Variant.price),
            func.bool_or(available > 0),
            name_key,
        )
        .select_from(Variant)
        .join(Product, Product.id == Variant.product_id)
        .where(*_visible_variant(tenant.id))
        .group_by(Product.id)
        .order_by(name_key, Product.id)
        .limit(limit + 1)
    )
    if q and q.strip():
        pattern = like_pattern(q.strip())
        query = query.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Product.description.ilike(pattern, escape="\\"),
            )
        )
    if category_id is not None:
        query = query.where(Product.category_id == category_id)
    if cursor:
        values = decode_cursor(cursor, 2)
        try:
            last_name, last_id = str(values[0]), uuid.UUID(str(values[1]))  # type: ignore[index]
        except (TypeError, ValueError):
            raise _CURSOR from None
        query = query.where(
            or_(name_key > last_name, and_(name_key == last_name, Product.id > last_id))
        )
    rows = (await db.execute(query)).all()
    page, more = rows[:limit], len(rows) > limit
    swatches = await _swatches(db, tenant.id, [r[0] for r in page])
    items = [
        StoreProductCard(
            code=code,
            name=name,
            category_id=cat,
            price_from=low,
            price_to=high,
            available=bool(avail),
            swatches=swatches.get(pid, []),
        )
        for pid, code, name, cat, low, high, avail, _ in page
    ]
    last = page[-1] if page else None
    next_cursor = encode_cursor([last[7], str(last[0])]) if more and last is not None else None
    return StoreProductPage(items=items, next_cursor=next_cursor)


async def _swatches(
    db: AsyncSession, tenant_id: uuid.UUID, product_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[StoreSwatch]]:
    if not product_ids:
        return {}
    rows = (
        await db.execute(
            select(
                Variant.product_id,
                AttributeValue.position,
                AttributeValue.id,
                AttributeValue.value,
                AttributeValue.swatch,
            )
            .select_from(Variant)
            .join(VariantValue, VariantValue.variant_id == Variant.id)
            .join(AttributeValue, AttributeValue.id == VariantValue.value_id)
            .where(
                Variant.tenant_id == tenant_id,
                Variant.product_id.in_(product_ids),
                Variant.status == ATIVO,
                AttributeValue.swatch.is_not(None),
            )
            .distinct()
            .order_by(Variant.product_id, AttributeValue.position, AttributeValue.id)
        )
    ).all()
    out: dict[uuid.UUID, list[StoreSwatch]] = {}
    for pid, _pos, _vid, value, swatch in rows:
        cores = out.setdefault(pid, [])
        if len(cores) < MAX_SWATCHES:
            cores.append(StoreSwatch(value=value, swatch=swatch))
    return out


# ---------- produto ----------


async def get_product(db: AsyncSession, tenant: Tenant, code: int) -> StoreProduct:
    row = (
        await db.execute(
            select(Product, Category.name)
            .outerjoin(
                Category,
                (Category.tenant_id == Product.tenant_id) & (Category.id == Product.category_id),
            )
            .where(*_visible_product(tenant.id), Product.code == code)
        )
    ).first()
    if row is None:
        raise _PRODUTO_404
    product: Product = row[0]
    category_name: str | None = row[1]

    warehouse_id = await _warehouse_id(db, tenant.id)
    grade, grade_key = grade_order(tenant.id)
    variants = (
        await db.execute(
            select(Variant.id, Variant.price, _available(tenant.id, warehouse_id))
            .outerjoin(grade, grade.c.variant_id == Variant.id)
            .where(
                Variant.tenant_id == tenant.id,
                Variant.product_id == product.id,
                Variant.status == ATIVO,
            )
            .order_by(grade_key, Variant.id)
        )
    ).all()
    options = await variant_options(db, tenant.id, [v[0] for v in variants])

    used_values = {o.value_id for opts in options.values() for o in opts}
    groups = await _option_groups(db, tenant.id, product.id, used_values)
    prices = [v[1] for v in variants]
    return StoreProduct(
        code=product.code,
        name=product.name,
        description=product.description,
        category_id=product.category_id,
        category_name=category_name,
        unit=product.unit,  # type: ignore[arg-type]
        price_from=min(prices),
        price_to=max(prices),
        available=any(v[2] > 0 for v in variants),
        options=groups,
        variants=[
            StoreVariant(
                id=vid,
                options=[
                    StoreVariantOption(attribute_id=o.attribute_id, value_id=o.value_id)
                    for o in options.get(vid, [])
                ],
                price=price,
                available=avail > 0,
            )
            for vid, price, avail in variants
        ],
    )


async def _option_groups(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, used: set[uuid.UUID]
) -> list[StoreOptionGroup]:
    """Atributos do produto na ordem dele; valores na ordem da grade, só os usados."""
    if not used:
        return []
    rows = (
        await db.execute(
            select(
                Attribute.id,
                Attribute.name,
                AttributeValue.id,
                AttributeValue.value,
                AttributeValue.swatch,
            )
            .join(ProductAttribute, ProductAttribute.attribute_id == Attribute.id)
            .join(AttributeValue, AttributeValue.attribute_id == Attribute.id)
            .where(
                ProductAttribute.tenant_id == tenant_id,
                ProductAttribute.product_id == product_id,
                AttributeValue.id.in_(used),
            )
            .order_by(ProductAttribute.position, AttributeValue.position, AttributeValue.id)
        )
    ).all()
    groups: dict[uuid.UUID, StoreOptionGroup] = {}
    for a_id, a_name, v_id, value, swatch in rows:
        group = groups.setdefault(
            a_id, StoreOptionGroup(attribute_id=a_id, attribute=a_name, values=[])
        )
        group.values.append(StoreOptionValue(value_id=v_id, value=value, swatch=swatch))
    return list(groups.values())


# ---------- sacola ----------


@dataclass
class _CartRow:
    code: int
    name: str
    available: int


async def quote_cart(db: AsyncSession, tenant: Tenant, body: CartQuoteIn) -> CartQuoteOut:
    wanted = [i.variant_id for i in body.items]
    warehouse_id = await _warehouse_id(db, tenant.id)
    rows = (
        await db.execute(
            select(Variant.id, Product.code, Product.name, _available(tenant.id, warehouse_id))
            .join(Product, Product.id == Variant.product_id)
            .where(*_visible_variant(tenant.id), Variant.id.in_(wanted))
        )
    ).all()
    found = {
        vid: _CartRow(code, name, int(Decimal(avail).to_integral_value(ROUND_FLOOR)))
        for vid, code, name, avail in rows
    }

    accepted: dict[uuid.UUID, int] = {}
    for item in body.items:
        row = found.get(item.variant_id)
        if row is not None and row.available > 0:
            accepted[item.variant_id] = min(item.quantity, row.available)

    priced: dict[uuid.UUID, tuple[Decimal, Decimal, bool]] = {}
    if accepted:
        quote = await pricing.quote(
            db,
            tenant.id,
            QuoteIn(
                items=[QuoteItemIn(variant_id=v, quantity=Decimal(q)) for v, q in accepted.items()]
            ),
        )
        priced = {i.variant_id: (i.unit_price, i.total, i.rule == "atacado") for i in quote.items}
    options = await variant_options(db, tenant.id, list(accepted))

    lines: list[CartLineOut] = []
    subtotal, count, changed = ZERO, 0, False
    for item in body.items:
        vid = item.variant_id
        if vid not in accepted:
            changed = True
            lines.append(
                CartLineOut(
                    variant_id=vid,
                    status="indisponivel",
                    product_code=None,
                    product_name=None,
                    options=[],
                    quantity=0,
                    max_quantity=None,
                    unit_price=None,
                    line_total=ZERO,
                    wholesale=False,
                )
            )
            continue
        row, qty = found[vid], accepted[vid]
        unit_price, total, wholesale = priced[vid]
        adjusted = qty < item.quantity
        changed = changed or adjusted
        subtotal += total
        count += qty
        lines.append(
            CartLineOut(
                variant_id=vid,
                status="ajustado" if adjusted else "ok",
                product_code=row.code,
                product_name=row.name,
                options=[
                    CartLineOption(attribute=o.attribute, value=o.value)
                    for o in options.get(vid, [])
                ],
                quantity=qty,
                max_quantity=row.available if adjusted else None,
                unit_price=unit_price,
                line_total=total,
                wholesale=wholesale,
            )
        )
    return CartQuoteOut(items=lines, subtotal=subtotal, item_count=count, changed=changed)


# ---------- imagens da marca publicada ----------


async def published_asset(
    db: AsyncSession, storage: FileStorage | None, tenant: Tenant, asset_id: uuid.UUID
) -> brand_service.AssetFile:
    latest: BrandVersion | None = await db.scalar(
        select(BrandVersion)
        .where(BrandVersion.tenant_id == tenant.id)
        .order_by(BrandVersion.version.desc())
        .limit(1)
    )
    if latest is None:
        raise _IMAGEM_404
    used = {str(latest.settings.get(f)) for f in _ASSET_FIELDS if latest.settings.get(f)}
    if str(asset_id) not in used:
        raise _IMAGEM_404
    try:
        return await brand_service.download_asset(db, storage, tenant.id, asset_id)
    except brand_service.BrandError as e:
        raise StoreError(e.status, e.code, e.message) from None
