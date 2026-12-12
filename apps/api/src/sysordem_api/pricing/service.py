"""Regras de preço (ADR-0020).

O cálculo (`quote`) é a única fonte de preço para sacola, PDV e pedido: não grava nada e não
depende de permissão, para o pedido (ORD-001) e a loja pública chamarem dentro da própria
transação. Prioridade por item: lista escolhida > atacado (mínimo de peças no pedido) > varejo.
"""

import uuid
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import case, delete, func, literal, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.catalog.listing import (
    decode_cursor,
    encode_cursor,
    grade_array,
    grade_order,
    like_pattern,
    variant_options,
)
from sysordem_api.catalog.models import Product, Variant
from sysordem_api.db import utcnow
from sysordem_api.parties.service import PartyError, customer_price_list
from sysordem_api.pricing.models import KIND_ATACADO, KIND_PERSONALIZADA, PriceList, PriceListItem
from sysordem_api.pricing.schemas import (
    PriceListItemOut,
    PriceListItemPage,
    PriceListItemsResult,
    PriceListItemsSet,
    PriceListOut,
    PriceListUpdate,
    PriceRule,
    QuoteIn,
    QuoteItemOut,
    QuoteOut,
    WholesaleStatus,
)
from sysordem_api.stock.schemas import DISCRETE_UNITS

WHOLESALE_NAME = "Atacado"
DEFAULT_MIN_QUANTITY = 6
ATIVO = "ativo"
ZERO = Decimal("0")
CENT = Decimal("0.01")


class PricingError(Exception):
    """Regra de preço violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


def _constraint(e: IntegrityError) -> str | None:
    return getattr(getattr(e.orig, "diag", None), "constraint_name", None)


def money(value: Decimal) -> Decimal:
    """Centavos, meio para cima (como na nota e na maquininha)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


# ---------- listas ----------


async def _wholesale(db: AsyncSession, tenant_id: uuid.UUID) -> PriceList | None:
    return await db.scalar(
        select(PriceList).where(PriceList.tenant_id == tenant_id, PriceList.kind == KIND_ATACADO)
    )


async def wholesale_list(db: AsyncSession, tenant_id: uuid.UUID) -> PriceList:
    """A lista de atacado da empresa, criada inativa na primeira vez (índice único na corrida)."""
    found = await _wholesale(db, tenant_id)
    if found is not None:
        return found
    now = utcnow()
    await db.execute(
        pg_insert(PriceList)
        .values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            name=WHOLESALE_NAME,
            kind=KIND_ATACADO,
            status="inativa",
            min_quantity=DEFAULT_MIN_QUANTITY,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing()
    )
    created = await _wholesale(db, tenant_id)
    if created is None:  # pragma: no cover - só se já houver lista personalizada "Atacado"
        raise RuntimeError("lista de atacado não criada")
    return created


def _count(list_id: Any) -> Any:
    return (
        select(func.count())
        .select_from(PriceListItem)
        .where(PriceListItem.price_list_id == list_id)
        .scalar_subquery()
    )


def _list_out(pl: PriceList, item_count: int) -> PriceListOut:
    return PriceListOut(
        id=pl.id,
        name=pl.name,
        kind=pl.kind,  # type: ignore[arg-type]
        status=pl.status,  # type: ignore[arg-type]
        min_quantity=pl.min_quantity,
        item_count=item_count,
        created_at=pl.created_at,
        updated_at=pl.updated_at,
    )


async def list_price_lists(db: AsyncSession, tenant_id: uuid.UUID) -> list[PriceListOut]:
    await wholesale_list(db, tenant_id)
    await db.commit()  # a lista de atacado pode ter acabado de nascer
    rows = (
        await db.execute(
            select(PriceList, _count(PriceList.id))
            .where(PriceList.tenant_id == tenant_id)
            .order_by(
                case((PriceList.kind == KIND_ATACADO, 0), else_=1), func.lower(PriceList.name)
            )
        )
    ).all()
    return [_list_out(pl, n) for pl, n in rows]


async def _get_list(
    db: AsyncSession, tenant_id: uuid.UUID, list_id: uuid.UUID, *, for_update: bool = False
) -> PriceList:
    query = select(PriceList).where(PriceList.tenant_id == tenant_id, PriceList.id == list_id)
    if for_update:
        query = query.with_for_update()
    found = await db.scalar(query)
    if found is None:
        raise PricingError("lista_nao_encontrada")
    return found


async def get_price_list(
    db: AsyncSession, tenant_id: uuid.UUID, list_id: uuid.UUID
) -> PriceListOut:
    pl = await _get_list(db, tenant_id, list_id)
    count = await db.scalar(select(_count(pl.id)))
    return _list_out(pl, count or 0)


async def _commit_or_name_taken(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) == "uq_price_lists_nome":
            raise PricingError("lista_ja_existe") from None
        raise


async def create_price_list(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, name: str
) -> PriceListOut:
    await wholesale_list(db, tenant_id)  # garante que "Atacado" já está reservado
    now = utcnow()
    pl = PriceList(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name=name,
        kind=KIND_PERSONALIZADA,
        status="ativa",
        min_quantity=None,
        created_at=now,
        updated_at=now,
    )
    db.add(pl)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.LISTA_PRECO_CRIADA,
        entity_type="lista_preco",
        entity_id=pl.id,
        changes={"name": name},
    )
    await _commit_or_name_taken(db)
    return await get_price_list(db, tenant_id, pl.id)


async def update_price_list(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    list_id: uuid.UUID,
    body: PriceListUpdate,
) -> PriceListOut:
    pl = await _get_list(db, tenant_id, list_id, for_update=True)
    if body.min_quantity is not None and pl.kind != KIND_ATACADO:
        raise PricingError("campo_so_no_atacado")
    diff: dict[str, dict[str, str | None]] = {}
    for field in ("name", "status", "min_quantity"):
        new = getattr(body, field)
        old = getattr(pl, field)
        if new is not None and new != old:
            diff[field] = {"antes": None if old is None else str(old), "depois": str(new)}
            setattr(pl, field, new)
    if diff:
        pl.updated_at = utcnow()
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.LISTA_PRECO_ALTERADA,
            entity_type="lista_preco",
            entity_id=pl.id,
            changes=diff,
        )
    await _commit_or_name_taken(db)
    return await get_price_list(db, tenant_id, list_id)


# ---------- preços da lista ----------


async def list_items(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    list_id: uuid.UUID,
    *,
    q: str | None,
    product_id: uuid.UUID | None,
    only_priced: bool,
    limit: int,
    cursor: str | None,
    show_cost: bool,
) -> PriceListItemPage:
    pl = await _get_list(db, tenant_id, list_id)
    grade, grade_key = grade_order(tenant_id)
    name_key = func.lower(Product.name)
    query = (
        select(
            Variant.id,
            Variant.sku,
            Variant.price,
            Variant.cost,
            Product.id,
            Product.code,
            Product.name,
            Product.unit,
            PriceListItem.price,
            name_key,
            grade_key,
        )
        .join(Product, Product.id == Variant.product_id)
        .outerjoin(grade, grade.c.variant_id == Variant.id)
        .outerjoin(
            PriceListItem,
            (PriceListItem.variant_id == Variant.id) & (PriceListItem.price_list_id == pl.id),
        )
        .where(Variant.tenant_id == tenant_id, Variant.status == ATIVO, Product.status == ATIVO)
        .order_by(name_key, Product.id, grade_key, Variant.id)
        .limit(limit + 1)
    )
    if product_id is not None:
        query = query.where(Variant.product_id == product_id)
    if only_priced:
        query = query.where(PriceListItem.price.is_not(None))
    if q and q.strip():
        pattern = like_pattern(q.strip())
        query = query.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Variant.sku.ilike(pattern, escape="\\"),
                Variant.barcode.ilike(pattern, escape="\\"),
            )
        )
    if cursor:
        values = decode_cursor(cursor, 4)
        if values is None:
            raise PricingError("cursor_invalido")
        name, pid, key, vid = values
        try:
            after_key = [int(k) for k in key]
            after_pid, after_vid = uuid.UUID(str(pid)), uuid.UUID(str(vid))
        except (ValueError, TypeError):
            raise PricingError("cursor_invalido") from None
        query = query.where(
            tuple_(name_key, Product.id, grade_key, Variant.id)
            > tuple_(
                literal(str(name)), literal(after_pid), grade_array(after_key), literal(after_vid)
            )
        )
    rows = (await db.execute(query)).all()
    page = rows[:limit]
    options = await variant_options(db, tenant_id, [r[0] for r in page])
    items = [
        PriceListItemOut(
            variant_id=vid,
            product_id=pid,
            product_code=code,
            product_name=name,
            sku=sku,
            options=options.get(vid, []),
            unit=unit,
            base_price=base,
            price=price,
            cost=cost if show_cost else None,
        )
        for vid, sku, base, cost, pid, code, name, unit, price, _, _ in page
    ]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1]
        next_cursor = encode_cursor([last[9], str(last[4]), list(last[10]), str(last[0])])
    return PriceListItemPage(items=items, next_cursor=next_cursor)


async def set_items(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    list_id: uuid.UUID,
    body: PriceListItemsSet,
) -> PriceListItemsResult:
    pl = await _get_list(db, tenant_id, list_id, for_update=True)
    wanted = {i.variant_id: None if i.price is None else money(i.price) for i in body.items}
    skus = dict(
        (
            await db.execute(
                select(Variant.id, Variant.sku).where(
                    Variant.tenant_id == tenant_id, Variant.id.in_(wanted)
                )
            )
        ).all()
    )
    missing = sorted(set(wanted) - set(skus), key=str)
    if missing:
        raise PricingError("variante_nao_encontrada", [{"variant_id": str(v)} for v in missing])
    current = {
        vid: price
        for vid, price in (
            await db.execute(
                select(PriceListItem.variant_id, PriceListItem.price).where(
                    PriceListItem.price_list_id == pl.id, PriceListItem.variant_id.in_(wanted)
                )
            )
        ).all()
    }
    now = utcnow()
    to_set = [(v, p) for v, p in wanted.items() if p is not None and current.get(v) != p]
    to_remove = [v for v, p in wanted.items() if p is None and v in current]
    if to_set:
        stmt = pg_insert(PriceListItem).values(
            [
                {
                    "price_list_id": pl.id,
                    "variant_id": v,
                    "tenant_id": tenant_id,
                    "price": p,
                    "updated_at": now,
                }
                for v, p in to_set
            ]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["price_list_id", "variant_id"],
                set_={"price": stmt.excluded.price, "updated_at": stmt.excluded.updated_at},
            )
        )
    if to_remove:
        await db.execute(
            delete(PriceListItem).where(
                PriceListItem.price_list_id == pl.id, PriceListItem.variant_id.in_(to_remove)
            )
        )
    if to_set or to_remove:
        pl.updated_at = now
        changed = [*to_set, *((v, None) for v in to_remove)]
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.PRECOS_ALTERADOS,
            entity_type="lista_preco",
            entity_id=pl.id,
            changes={
                "itens": [
                    {
                        "sku": skus[v],
                        "antes": None if current.get(v) is None else str(current[v]),
                        "depois": None if p is None else str(p),
                    }
                    for v, p in sorted(changed, key=lambda c: skus[c[0]])
                ]
            },
        )
    await db.commit()
    return PriceListItemsResult(updated=len(to_set), removed=len(to_remove))


# ---------- cálculo ----------


@dataclass(frozen=True)
class _Line:
    sku: str
    base: Decimal
    unit: str


async def quote(db: AsyncSession, tenant_id: uuid.UUID, body: QuoteIn) -> QuoteOut:
    """Preço de cada item e do pedido. Não grava nada; o pedido guarda o resultado."""
    wanted = {i.variant_id: i.quantity for i in body.items}
    rows = (
        await db.execute(
            select(
                Variant.id, Variant.sku, Variant.price, Variant.status, Product.status, Product.unit
            )
            .join(Product, Product.id == Variant.product_id)
            .where(Variant.tenant_id == tenant_id, Variant.id.in_(wanted))
        )
    ).all()
    lines = {vid: _Line(sku, price, unit) for vid, sku, price, _, _, unit in rows}
    missing = sorted(set(wanted) - set(lines), key=str)
    if missing:
        raise PricingError("variante_nao_encontrada", [{"variant_id": str(v)} for v in missing])
    inactive = [
        {"variant_id": str(vid), "sku": sku}
        for vid, sku, _, v_status, p_status, _ in rows
        if v_status != ATIVO or p_status != ATIVO
    ]
    if inactive:
        raise PricingError("variante_inativa", inactive)
    fractional = [
        {"variant_id": str(v), "unit": lines[v].unit}
        for v, q in wanted.items()
        if lines[v].unit in DISCRETE_UNITS and q != q.to_integral_value()
    ]
    if fractional:
        raise PricingError("quantidade_fracionada", fractional)

    custom: PriceList | None = None
    list_id = body.price_list_id
    if body.customer_id is not None:
        # Lista desligada depois de vinculada não é erro: o cliente cai no atacado/varejo.
        try:
            list_id = await customer_price_list(db, tenant_id, body.customer_id)
        except PartyError:
            raise PricingError("cliente_nao_encontrado") from None
    if list_id is not None:
        custom = await db.scalar(
            select(PriceList).where(
                PriceList.tenant_id == tenant_id,
                PriceList.id == list_id,
                PriceList.kind == KIND_PERSONALIZADA,
                PriceList.status == "ativa",
            )
        )
        if custom is None:
            raise PricingError("lista_nao_encontrada")
    wholesale = await _wholesale(db, tenant_id)
    wholesale_on = wholesale is not None and wholesale.status == "ativa"

    list_ids = [pl.id for pl in (custom, wholesale if wholesale_on else None) if pl is not None]
    prices: dict[tuple[uuid.UUID, uuid.UUID], Decimal] = {}
    if list_ids:
        prices = {
            (lid, vid): price
            for lid, vid, price in (
                await db.execute(
                    select(
                        PriceListItem.price_list_id, PriceListItem.variant_id, PriceListItem.price
                    ).where(
                        PriceListItem.price_list_id.in_(list_ids),
                        PriceListItem.variant_id.in_(wanted),
                    )
                )
            ).all()
        }

    counted = sum((q for v, q in wanted.items() if lines[v].unit in DISCRETE_UNITS), ZERO)
    minimum = wholesale.min_quantity if wholesale_on and wholesale is not None else None
    reached = minimum is not None and counted >= minimum

    items: list[QuoteItemOut] = []
    subtotal = base_subtotal = ZERO
    for item in body.items:
        v, q = item.variant_id, item.quantity
        line = lines[v]
        unit_price, used = line.base, None
        rule: PriceRule = "varejo"
        if custom is not None and (custom.id, v) in prices:
            unit_price, used, rule = prices[(custom.id, v)], custom.id, "lista"
        elif reached and wholesale is not None and (wholesale.id, v) in prices:
            unit_price, used, rule = prices[(wholesale.id, v)], wholesale.id, "atacado"
        total = money(unit_price * q)
        subtotal += total
        base_subtotal += money(line.base * q)
        items.append(
            QuoteItemOut(
                variant_id=v,
                sku=line.sku,
                quantity=q,
                base_price=line.base,
                unit_price=unit_price,
                rule=rule,
                price_list_id=used,
                total=total,
            )
        )
    return QuoteOut(
        items=items,
        subtotal=subtotal,
        base_subtotal=base_subtotal,
        savings=max(base_subtotal - subtotal, ZERO),
        wholesale=WholesaleStatus(
            active=wholesale_on,
            min_quantity=minimum,
            counted=counted,
            reached=reached,
            missing=max(Decimal(minimum) - counted, ZERO) if minimum is not None else ZERO,
        ),
    )
