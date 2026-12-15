"""Regras do catálogo (ADR-0018).

Roda DEPOIS do TenantDep: o contexto do RLS já aponta para a empresa ativa, e toda consulta
também filtra por `tenant_id` (defesa em profundidade). Ids vindos do cliente só valem se
aparecerem nessas consultas; as FKs compostas seguram o resto no banco.
"""

import base64
import binascii
import itertools
import json
import re
import unicodedata
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import delete, exists, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from sysordem_api.audit import service as audit
from sysordem_api.audit.service import Actor, AuditAction
from sysordem_api.catalog import codes
from sysordem_api.catalog.models import (
    Attribute,
    AttributeValue,
    CatalogCounter,
    Category,
    Product,
    ProductAttribute,
    Variant,
    VariantValue,
)
from sysordem_api.catalog.schemas import (
    MAX_VARIANTS_PER_PRODUCT,
    AttributeOut,
    AttributeValueOut,
    CategoryOut,
    CodeLookupOut,
    ProductAttributeOut,
    ProductOut,
    ProductPage,
    ProductSummary,
    SegmentApplyOut,
    VariantOption,
    VariantOut,
)
from sysordem_api.catalog.templates import TEMPLATES
from sysordem_api.db import utcnow
from sysordem_api.tenants.models import Tenant


class CatalogError(Exception):
    """Regra do catálogo violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# Índices únicos → código de erro do contrato.
_UNIQUE_ERRORS = {
    "uq_catalog_attributes_nome": "atributo_ja_existe",
    "uq_catalog_attribute_values_valor": "valor_ja_existe",
    "uq_catalog_categories_nome": "categoria_ja_existe",
    "uq_product_variants_sku": "sku_em_uso",
    "uq_product_variants_barcode": "codigo_barras_em_uso",
    "fk_product_variant_values_value": "valor_em_uso",
}


async def _commit(db: AsyncSession) -> None:
    """Commit que traduz violação de unicidade em erro de negócio."""
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        name = getattr(getattr(e.orig, "diag", None), "constraint_name", None)
        if name in _UNIQUE_ERRORS:
            raise CatalogError(_UNIQUE_ERRORS[name]) from None
        raise


async def _flush(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError as e:
        await db.rollback()
        name = getattr(getattr(e.orig, "diag", None), "constraint_name", None)
        if name in _UNIQUE_ERRORS:
            raise CatalogError(_UNIQUE_ERRORS[name]) from None
        raise


async def _lock_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Serializa operações que dependem do estado de toda a empresa (código, modelos)."""
    await db.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())


# =====================================================================================
# Atributos
# =====================================================================================


def _value_out(v: AttributeValue) -> AttributeValueOut:
    return AttributeValueOut(id=v.id, value=v.value, swatch=v.swatch, position=v.position)


async def list_attributes(
    db: AsyncSession, tenant_id: uuid.UUID, ids: Sequence[uuid.UUID] | None = None
) -> list[AttributeOut]:
    query = select(Attribute).where(Attribute.tenant_id == tenant_id)
    if ids is not None:
        query = query.where(Attribute.id.in_(ids))
    attrs = (await db.scalars(query.order_by(func.lower(Attribute.name)))).all()
    if not attrs:
        return []
    values = (
        await db.scalars(
            select(AttributeValue)
            .where(
                AttributeValue.tenant_id == tenant_id,
                AttributeValue.attribute_id.in_([a.id for a in attrs]),
            )
            .order_by(AttributeValue.position, func.lower(AttributeValue.value))
        )
    ).all()
    by_attr: dict[uuid.UUID, list[AttributeValueOut]] = {a.id: [] for a in attrs}
    for v in values:
        by_attr[v.attribute_id].append(_value_out(v))
    return [AttributeOut(id=a.id, name=a.name, values=by_attr[a.id]) for a in attrs]


async def get_attribute(
    db: AsyncSession, tenant_id: uuid.UUID, attribute_id: uuid.UUID
) -> AttributeOut:
    found = await list_attributes(db, tenant_id, [attribute_id])
    if not found:
        raise CatalogError("atributo_nao_encontrado")
    return found[0]


async def _attribute_row(
    db: AsyncSession, tenant_id: uuid.UUID, attribute_id: uuid.UUID
) -> Attribute:
    attr = await db.scalar(
        select(Attribute).where(Attribute.tenant_id == tenant_id, Attribute.id == attribute_id)
    )
    if attr is None:
        raise CatalogError("atributo_nao_encontrado")
    return attr


async def _append_values(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    attribute_id: uuid.UUID,
    values: Sequence[tuple[str, str | None]],
    *,
    skip_existing: bool,
) -> None:
    """Acrescenta valores no fim da grade. Repetido: erro, ou ignora (modelos de segmento)."""
    existing = (
        await db.execute(
            select(AttributeValue.value, AttributeValue.position).where(
                AttributeValue.tenant_id == tenant_id, AttributeValue.attribute_id == attribute_id
            )
        )
    ).all()
    taken = {v.casefold() for v, _ in existing}
    position = max((p for _, p in existing), default=-1) + 1
    for value, swatch in values:
        if value.casefold() in taken:
            if skip_existing:
                continue
            raise CatalogError("valor_ja_existe")
        taken.add(value.casefold())
        db.add(
            AttributeValue(
                tenant_id=tenant_id,
                attribute_id=attribute_id,
                value=value,
                swatch=swatch,
                position=position,
            )
        )
        position += 1


async def create_attribute(
    db: AsyncSession, tenant_id: uuid.UUID, name: str, values: Sequence[tuple[str, str | None]]
) -> AttributeOut:
    attr = Attribute(tenant_id=tenant_id, name=name)
    db.add(attr)
    await _flush(db)
    await _append_values(db, tenant_id, attr.id, values, skip_existing=False)
    await _commit(db)
    return await get_attribute(db, tenant_id, attr.id)


async def rename_attribute(
    db: AsyncSession, tenant_id: uuid.UUID, attribute_id: uuid.UUID, name: str
) -> AttributeOut:
    attr = await _attribute_row(db, tenant_id, attribute_id)
    attr.name = name
    await _commit(db)
    return await get_attribute(db, tenant_id, attribute_id)


async def add_values(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    attribute_id: uuid.UUID,
    values: Sequence[tuple[str, str | None]],
) -> AttributeOut:
    await _attribute_row(db, tenant_id, attribute_id)
    await _append_values(db, tenant_id, attribute_id, values, skip_existing=False)
    await _commit(db)
    return await get_attribute(db, tenant_id, attribute_id)


async def _value_row(
    db: AsyncSession, tenant_id: uuid.UUID, attribute_id: uuid.UUID, value_id: uuid.UUID
) -> AttributeValue:
    row = await db.scalar(
        select(AttributeValue).where(
            AttributeValue.tenant_id == tenant_id,
            AttributeValue.attribute_id == attribute_id,
            AttributeValue.id == value_id,
        )
    )
    if row is None:
        raise CatalogError("valor_nao_encontrado")
    return row


async def update_value(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    attribute_id: uuid.UUID,
    value_id: uuid.UUID,
    changes: dict[str, Any],
) -> AttributeOut:
    row = await _value_row(db, tenant_id, attribute_id, value_id)
    if changes.get("value") is not None:
        row.value = changes["value"]
    if "swatch" in changes:
        row.swatch = changes["swatch"]
    await _commit(db)
    return await get_attribute(db, tenant_id, attribute_id)


async def delete_value(
    db: AsyncSession, tenant_id: uuid.UUID, attribute_id: uuid.UUID, value_id: uuid.UUID
) -> None:
    await _value_row(db, tenant_id, attribute_id, value_id)
    in_use = await db.scalar(
        select(
            exists().where(VariantValue.tenant_id == tenant_id, VariantValue.value_id == value_id)
        )
    )
    if in_use:
        raise CatalogError("valor_em_uso")
    # Se uma variante passar a usar o valor entre a checagem e aqui, a FK recusa (valor_em_uso).
    await db.execute(
        delete(AttributeValue).where(
            AttributeValue.tenant_id == tenant_id, AttributeValue.id == value_id
        )
    )
    await _commit(db)


# =====================================================================================
# Categorias e modelos de segmento
# =====================================================================================


async def list_categories(db: AsyncSession, tenant_id: uuid.UUID) -> list[CategoryOut]:
    rows = await db.scalars(
        select(Category).where(Category.tenant_id == tenant_id).order_by(func.lower(Category.name))
    )
    return [CategoryOut(id=c.id, name=c.name) for c in rows]


async def create_category(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> CategoryOut:
    cat = Category(tenant_id=tenant_id, name=name)
    db.add(cat)
    await _commit(db)
    return CategoryOut(id=cat.id, name=cat.name)


async def rename_category(
    db: AsyncSession, tenant_id: uuid.UUID, category_id: uuid.UUID, name: str
) -> CategoryOut:
    cat = await _category_row(db, tenant_id, category_id)
    cat.name = name
    await _commit(db)
    return CategoryOut(id=cat.id, name=cat.name)


async def _category_row(db: AsyncSession, tenant_id: uuid.UUID, category_id: uuid.UUID) -> Category:
    cat = await db.scalar(
        select(Category).where(Category.tenant_id == tenant_id, Category.id == category_id)
    )
    if cat is None:
        raise CatalogError("categoria_nao_encontrada")
    return cat


async def apply_template(db: AsyncSession, tenant_id: uuid.UUID, code: str) -> SegmentApplyOut:
    """Copia o modelo para a empresa; aplicar de novo só acrescenta o que falta."""
    template = TEMPLATES.get(code)
    if template is None:
        raise CatalogError("modelo_nao_encontrado")
    await _lock_tenant(db, tenant_id)  # duas aplicações ao mesmo tempo não duplicam nada
    attrs = {
        a.name.casefold(): a
        for a in await db.scalars(select(Attribute).where(Attribute.tenant_id == tenant_id))
    }
    for t_attr in template.attributes:
        attr = attrs.get(t_attr.name.casefold())
        if attr is None:
            attr = Attribute(tenant_id=tenant_id, name=t_attr.name)
            db.add(attr)
            await _flush(db)
        await _append_values(
            db,
            tenant_id,
            attr.id,
            [(v.value, v.swatch) for v in t_attr.values],
            skip_existing=True,
        )
    cats = {
        c.casefold()
        for c in await db.scalars(select(Category.name).where(Category.tenant_id == tenant_id))
    }
    for name in template.categories:
        if name.casefold() not in cats:
            db.add(Category(tenant_id=tenant_id, name=name))
    await _commit(db)
    return SegmentApplyOut(
        attributes=await list_attributes(db, tenant_id),
        categories=await list_categories(db, tenant_id),
    )


# =====================================================================================
# Produtos e variantes
# =====================================================================================


@dataclass(frozen=True)
class _GradeValue:
    id: uuid.UUID
    attribute_id: uuid.UUID
    value: str
    position: int


def sku_part(value: str) -> str:
    """Trecho do SKU a partir do valor: sem acento, maiúsculo, só letras e números."""
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", plain.upper())[:8]


def option_key(value_ids: Sequence[uuid.UUID]) -> str:
    return ",".join(sorted(str(v) for v in value_ids))


async def _resolve_grade(
    db: AsyncSession, tenant_id: uuid.UUID, grade: Sequence[tuple[uuid.UUID, Sequence[uuid.UUID]]]
) -> list[list[_GradeValue]]:
    """Confere a grade pedida e devolve, por atributo, os valores na ordem da grade."""
    attr_ids = [a for a, _ in grade]
    if len(set(attr_ids)) != len(attr_ids):
        raise CatalogError("grade_invalida")
    found_attrs = set(
        await db.scalars(
            select(Attribute.id).where(Attribute.tenant_id == tenant_id, Attribute.id.in_(attr_ids))
        )
    )
    if found_attrs != set(attr_ids):
        raise CatalogError("grade_invalida")
    result: list[list[_GradeValue]] = []
    total = 1
    for attr_id, value_ids in grade:
        if len(set(value_ids)) != len(value_ids):
            raise CatalogError("grade_invalida")
        rows = (
            await db.execute(
                select(AttributeValue.id, AttributeValue.value, AttributeValue.position)
                .where(
                    AttributeValue.tenant_id == tenant_id,
                    AttributeValue.attribute_id == attr_id,
                    AttributeValue.id.in_(value_ids),
                )
                .order_by(AttributeValue.position)
            )
        ).all()
        if len(rows) != len(value_ids):  # valor inexistente ou de outro atributo
            raise CatalogError("grade_invalida")
        result.append([_GradeValue(i, attr_id, v, p) for i, v, p in rows])
        total *= len(rows)
    if total > MAX_VARIANTS_PER_PRODUCT:
        raise CatalogError("grade_grande_demais")
    return result


async def _skus_for(
    db: AsyncSession, tenant_id: uuid.UUID, code: int, combos: Sequence[Sequence[_GradeValue]]
) -> list[str]:
    """SKU `<código>-<valor>-<valor>`; se já existir (SKU digitado à mão), acrescenta -2, -3..."""
    prefix = str(code)
    taken = set(
        await db.scalars(
            select(Variant.sku).where(
                Variant.tenant_id == tenant_id,
                or_(Variant.sku == prefix, Variant.sku.like(f"{prefix}-%")),
            )
        )
    )
    skus: list[str] = []
    for combo in combos:
        parts = [prefix, *(sku_part(v.value) or str(v.position + 1) for v in combo)]
        base = "-".join(parts)[:36]
        sku, n = base, 2
        while sku in taken:
            sku, n = f"{base}-{n}", n + 1
        taken.add(sku)
        skus.append(sku)
    return skus


async def _internal_codes(db: AsyncSession, tenant_id: uuid.UUID, count: int) -> list[str]:
    """Reserva `count` códigos internos novos (ADR-0026).

    O contador só cresce e a reserva trava a linha da empresa até o fim da transação: dois
    cadastros ao mesmo tempo nunca pegam o mesmo número. Número que já existe como código de
    barras na empresa é pulado (e fica gasto), para a leitura nunca achar dois itens.
    """
    found: list[str] = []
    while len(found) < count:
        need = count - len(found)
        stmt = (
            pg_insert(CatalogCounter)
            .values(tenant_id=tenant_id, last_internal_code=need)
            .on_conflict_do_update(
                index_elements=[CatalogCounter.tenant_id],
                set_={"last_internal_code": CatalogCounter.last_internal_code + need},
            )
            .returning(CatalogCounter.last_internal_code)
        )
        last = int((await db.execute(stmt)).scalar_one())
        candidates = [codes.internal_code(n) for n in range(last - need + 1, last + 1)]
        taken = set(
            await db.scalars(
                select(Variant.barcode).where(
                    Variant.tenant_id == tenant_id, Variant.barcode.in_(candidates)
                )
            )
        )
        found.extend(c for c in candidates if c not in taken)
    return found


def _insert_variants(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    combos: Sequence[Sequence[_GradeValue]],
    skus: Sequence[str],
    internal_codes: Sequence[str],
    price: Decimal,
    cost: Decimal | None,
) -> None:
    now = utcnow()
    for combo, sku, code in zip(combos, skus, internal_codes, strict=True):
        variant = Variant(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            product_id=product_id,
            sku=sku,
            barcode=None,
            internal_code=code,
            price=price,
            cost=cost,
            status="ativo",
            option_key=option_key([v.id for v in combo]),
            created_at=now,
            updated_at=now,
        )
        db.add(variant)
        for v in combo:
            db.add(VariantValue(variant_id=variant.id, value_id=v.id, tenant_id=tenant_id))


async def create_product(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    *,
    name: str,
    description: str | None,
    category_id: uuid.UUID | None,
    unit: str,
    grade: Sequence[tuple[uuid.UUID, Sequence[uuid.UUID]]],
    price: Decimal,
    cost: Decimal | None,
    show_cost: bool,
) -> ProductOut:
    if category_id is not None:
        await _category_row(db, tenant_id, category_id)
    values = await _resolve_grade(db, tenant_id, grade)
    combos = list(itertools.product(*values))  # sem grade: uma combinação vazia
    await _lock_tenant(db, tenant_id)  # código sequencial sem buraco nem repetição
    last_code = await db.scalar(
        select(func.coalesce(func.max(Product.code), 0)).where(Product.tenant_id == tenant_id)
    )
    code = int(last_code or 0) + 1
    now = utcnow()
    product = Product(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        code=code,
        name=name,
        description=description,
        category_id=category_id,
        unit=unit,
        status="ativo",
        created_at=now,
        updated_at=now,
    )
    db.add(product)
    await _flush(db)
    for position, attr_values in enumerate(values):
        db.add(
            ProductAttribute(
                product_id=product.id,
                attribute_id=attr_values[0].attribute_id,
                tenant_id=tenant_id,
                position=position,
            )
        )
    skus = await _skus_for(db, tenant_id, code, combos)
    internal = await _internal_codes(db, tenant_id, len(combos))
    _insert_variants(db, tenant_id, product.id, combos, skus, internal, price, cost)
    audit.record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.PRODUTO_CRIADO,
        entity_type="produto",
        entity_id=product.id,
        changes={"code": code, "name": name, "variants": len(combos), "price": str(price)},
    )
    await _commit(db)
    return await get_product(db, tenant_id, product.id, show_cost=show_cost)


async def _product_row(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, *, lock: bool = False
) -> Product:
    query = select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
    product = await db.scalar(query.with_for_update() if lock else query)
    if product is None:
        raise CatalogError("produto_nao_encontrado")
    return product


async def _variant_options(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID
) -> tuple[list[ProductAttributeOut], dict[uuid.UUID, list[tuple[int, int, VariantOption]]]]:
    """Atributos do produto e, por variante, as opções com (posição do atributo, do valor)."""
    attrs = (
        await db.execute(
            select(Attribute.id, Attribute.name, ProductAttribute.position)
            .join(ProductAttribute, ProductAttribute.attribute_id == Attribute.id)
            .where(
                ProductAttribute.tenant_id == tenant_id, ProductAttribute.product_id == product_id
            )
            .order_by(ProductAttribute.position)
        )
    ).all()
    attr_pos = {a_id: (pos, name) for a_id, name, pos in attrs}
    rows = (
        await db.execute(
            select(
                VariantValue.variant_id,
                AttributeValue.attribute_id,
                AttributeValue.id,
                AttributeValue.value,
                AttributeValue.swatch,
                AttributeValue.position,
            )
            .join(AttributeValue, AttributeValue.id == VariantValue.value_id)
            .join(Variant, Variant.id == VariantValue.variant_id)
            .where(VariantValue.tenant_id == tenant_id, Variant.product_id == product_id)
        )
    ).all()
    options: dict[uuid.UUID, list[tuple[int, int, VariantOption]]] = {}
    for variant_id, attr_id, value_id, value, swatch, value_pos in rows:
        a_pos, a_name = attr_pos[attr_id]
        option = VariantOption(
            attribute_id=attr_id, attribute=a_name, value_id=value_id, value=value, swatch=swatch
        )
        options.setdefault(variant_id, []).append((a_pos, value_pos, option))
    return [ProductAttributeOut(id=a, name=n) for a, n, _ in attrs], options


def _variant_out(
    v: Variant, opts: list[tuple[int, int, VariantOption]], show_cost: bool
) -> VariantOut:
    return VariantOut(
        id=v.id,
        sku=v.sku,
        barcode=v.barcode,
        internal_code=v.internal_code,
        options=[o for _, _, o in sorted(opts, key=lambda t: t[0])],
        price=v.price,
        cost=v.cost if show_cost else None,
        status=v.status,  # type: ignore[arg-type]
    )


async def get_product(
    db: AsyncSession, tenant_id: uuid.UUID, product_id: uuid.UUID, *, show_cost: bool
) -> ProductOut:
    product = await _product_row(db, tenant_id, product_id)
    category = (
        await _category_row(db, tenant_id, product.category_id) if product.category_id else None
    )
    attributes, options = await _variant_options(db, tenant_id, product_id)
    variants = (
        await db.scalars(
            select(Variant).where(Variant.tenant_id == tenant_id, Variant.product_id == product_id)
        )
    ).all()

    def grade_order(v: Variant) -> tuple[Any, ...]:
        opts = sorted(options.get(v.id, []), key=lambda t: t[0])
        return (*(value_pos for _, value_pos, _ in opts), v.created_at, v.sku)

    return ProductOut(
        id=product.id,
        code=product.code,
        name=product.name,
        description=product.description,
        category=CategoryOut(id=category.id, name=category.name) if category else None,
        unit=product.unit,  # type: ignore[arg-type]
        status=product.status,  # type: ignore[arg-type]
        attributes=attributes,
        variants=[
            _variant_out(v, options.get(v.id, []), show_cost)
            for v in sorted(variants, key=grade_order)
        ],
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


def _diff(row: object, changes: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Antes e depois só do que mudou; valores em texto para o JSON da auditoria."""
    out: dict[str, dict[str, Any]] = {}
    for field, new in changes.items():
        old = getattr(row, field)
        if old != new:
            out[field] = {
                "antes": None if old is None else str(old),
                "depois": None if new is None else str(new),
            }
            setattr(row, field, new)
    return out


async def update_product(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    product_id: uuid.UUID,
    changes: dict[str, Any],
    *,
    show_cost: bool,
) -> ProductOut:
    # Campos obrigatórios enviados como null não mudam nada.
    changes = {
        k: v for k, v in changes.items() if v is not None or k in ("description", "category_id")
    }
    product = await _product_row(db, tenant_id, product_id, lock=True)
    if changes.get("category_id") is not None:
        await _category_row(db, tenant_id, changes["category_id"])
    diff = _diff(product, changes)
    if diff:
        product.updated_at = utcnow()
        audit.record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.PRODUTO_ALTERADO,
            entity_type="produto",
            entity_id=product_id,
            changes=diff,
        )
    await _commit(db)
    return await get_product(db, tenant_id, product_id, show_cost=show_cost)


async def add_variants(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    product_id: uuid.UUID,
    grade: Sequence[tuple[uuid.UUID, Sequence[uuid.UUID]]],
    price: Decimal,
    cost: Decimal | None,
    *,
    show_cost: bool,
) -> ProductOut:
    product = await _product_row(db, tenant_id, product_id, lock=True)
    product_attrs = set(
        await db.scalars(
            select(ProductAttribute.attribute_id).where(
                ProductAttribute.tenant_id == tenant_id, ProductAttribute.product_id == product_id
            )
        )
    )
    if not product_attrs or product_attrs != {a for a, _ in grade}:
        raise CatalogError("grade_invalida")  # precisa ser exatamente a grade do produto
    order = dict(
        (
            await db.execute(
                select(ProductAttribute.attribute_id, ProductAttribute.position).where(
                    ProductAttribute.tenant_id == tenant_id,
                    ProductAttribute.product_id == product_id,
                )
            )
        ).all()
    )
    grade = sorted(grade, key=lambda g: order[g[0]])
    values = await _resolve_grade(db, tenant_id, grade)
    existing = set(
        await db.scalars(
            select(Variant.option_key).where(
                Variant.tenant_id == tenant_id, Variant.product_id == product_id
            )
        )
    )
    combos = [
        c for c in itertools.product(*values) if option_key([v.id for v in c]) not in existing
    ]
    if len(existing) + len(combos) > MAX_VARIANTS_PER_PRODUCT:
        raise CatalogError("grade_grande_demais")
    if combos:
        skus = await _skus_for(db, tenant_id, product.code, combos)
        internal = await _internal_codes(db, tenant_id, len(combos))
        _insert_variants(db, tenant_id, product_id, combos, skus, internal, price, cost)
        product.updated_at = utcnow()
        audit.record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.VARIANTES_CRIADAS,
            entity_type="produto",
            entity_id=product_id,
            changes={"skus": skus, "price": str(price)},
        )
    await _commit(db)
    return await get_product(db, tenant_id, product_id, show_cost=show_cost)


async def update_variant(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    product_id: uuid.UUID,
    variant_id: uuid.UUID,
    changes: dict[str, Any],
    *,
    show_cost: bool,
) -> VariantOut:
    # sku, preço e situação são obrigatórios: null não muda nada. Custo e código de barras
    # aceitam null (tirar).
    changes = {k: v for k, v in changes.items() if v is not None or k in ("cost", "barcode")}
    variant = await db.scalar(
        select(Variant)
        .where(
            Variant.tenant_id == tenant_id,
            Variant.product_id == product_id,
            Variant.id == variant_id,
        )
        .with_for_update()
    )
    if variant is None:
        raise CatalogError("variante_nao_encontrada")
    new_barcode = changes.get("barcode")
    if new_barcode is not None and await db.scalar(
        select(
            exists().where(
                Variant.tenant_id == tenant_id,
                Variant.internal_code == new_barcode,
                Variant.id != variant_id,
            )
        )
    ):
        # O código de barras não pode ser o código interno de outra variante (ADR-0026).
        raise CatalogError("codigo_barras_em_uso")
    diff = _diff(variant, changes)
    if diff:
        variant.updated_at = utcnow()
        audit.record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.VARIANTE_ALTERADA,
            entity_type="variante",
            entity_id=variant_id,
            changes=diff,
        )
    await _commit(db)
    _, options = await _variant_options(db, tenant_id, product_id)
    return _variant_out(variant, options.get(variant_id, []), show_cost)


# ---------- lista paginada ----------


def _encode_cursor(name_key: str, product_id: uuid.UUID) -> str:
    raw = json.dumps([name_key, str(product_id)], ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        name_key, product_id = json.loads(raw)
        return str(name_key), uuid.UUID(str(product_id))
    except (ValueError, TypeError, binascii.Error):
        raise CatalogError("cursor_invalido") from None


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def list_products(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    q: str | None,
    category_id: uuid.UUID | None,
    status: str | None,
    limit: int,
    cursor: str | None,
) -> ProductPage:
    name_key = func.lower(Product.name)
    query = (
        select(
            Product.id,
            Product.code,
            Product.name,
            Product.status,
            Category.id,
            Category.name,
            func.count(Variant.id),
            func.min(Variant.price),
            func.max(Variant.price),
            name_key,
        )
        .join(Variant, Variant.product_id == Product.id)
        .outerjoin(Category, Category.id == Product.category_id)
        .where(Product.tenant_id == tenant_id)
        .group_by(Product.id, Category.id)
        .order_by(name_key, Product.id)
        .limit(limit + 1)
    )
    if category_id is not None:
        query = query.where(Product.category_id == category_id)
    if status is not None:
        query = query.where(Product.status == status)
    if q and q.strip():
        pattern = _like(q.strip())
        # Alias: a consulta de fora já junta Variant; sem ele o EXISTS seria
        # correlacionado por inteiro e ficaria sem FROM.
        match = aliased(Variant)
        query = query.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                exists().where(
                    match.tenant_id == tenant_id,
                    match.product_id == Product.id,
                    or_(
                        match.sku.ilike(pattern, escape="\\"),
                        match.barcode.ilike(pattern, escape="\\"),
                        match.internal_code.ilike(pattern, escape="\\"),
                    ),
                ),
            )
        )
    if cursor:
        after_name, after_id = _decode_cursor(cursor)
        query = query.where(tuple_(name_key, Product.id) > tuple_(after_name, after_id))
    rows = (await db.execute(query)).all()
    page = rows[:limit]
    items = [
        ProductSummary(
            id=pid,
            code=code,
            name=name,
            category=CategoryOut(id=cid, name=cname) if cid else None,
            status=st,
            variant_count=count,
            price_min=pmin,
            price_max=pmax,
        )
        for pid, code, name, st, cid, cname, count, pmin, pmax, _ in page
    ]
    next_cursor = _encode_cursor(page[-1][9], page[-1][0]) if len(rows) > limit else None
    return ProductPage(items=items, next_cursor=next_cursor)


# ---------- leitura por código (CAT-002) ----------


async def find_by_code(
    db: AsyncSession, tenant_id: uuid.UUID, code: str, *, show_cost: bool
) -> CodeLookupOut:
    """Acha a variante pelo código de barras ou pelo código interno (ADR-0026).

    Os dois nunca se repetem na empresa; se um dia baterem, vale o código de barras.
    """
    variant = await db.scalar(
        select(Variant).where(Variant.tenant_id == tenant_id, Variant.barcode == code)
    )
    matched: Literal["barcode", "internal_code"] = "barcode"
    if variant is None:
        variant = await db.scalar(
            select(Variant).where(Variant.tenant_id == tenant_id, Variant.internal_code == code)
        )
        matched = "internal_code"
    if variant is None:
        raise CatalogError("codigo_nao_encontrado")
    product = await _product_row(db, tenant_id, variant.product_id)
    _, options = await _variant_options(db, tenant_id, product.id)
    return CodeLookupOut(
        product_id=product.id,
        product_code=product.code,
        product_name=product.name,
        unit=product.unit,  # type: ignore[arg-type]
        matched=matched,
        variant=_variant_out(variant, options.get(variant.id, []), show_cost),
    )


async def product_status(db: AsyncSession, product_id: uuid.UUID) -> str | None:
    """Situação atual do produto (RLS da empresa ativa já aplicado)."""
    return await db.scalar(select(Product.status).where(Product.id == product_id))
