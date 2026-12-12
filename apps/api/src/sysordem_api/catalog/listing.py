"""Peças de consulta reaproveitadas por telas que listam variantes (estoque, preços).

- `variant_options`: as opções (atributo → valor) de cada variante, na ordem do produto.
- `grade_order`: chave de ordenação na ordem da grade (P, M, G…), para paginar por cursor.
- `like_pattern`: termo de busca com curingas escapados.
- `encode_cursor` / `decode_cursor`: cursor opaco em base64 de uma lista JSON.
"""

import base64
import binascii
import json
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, Integer, Subquery, cast, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.catalog.models import (
    Attribute,
    AttributeValue,
    ProductAttribute,
    Variant,
    VariantValue,
)
from sysordem_api.catalog.schemas import VariantOption


def like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def encode_cursor(values: list[Any]) -> str:
    raw = json.dumps(values, ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str, size: int) -> list[Any] | None:
    """A lista do cursor, ou `None` se ele foi adulterado ou tem outro formato."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        values = json.loads(raw)
    except (ValueError, TypeError, binascii.Error):
        return None
    if not isinstance(values, list) or len(values) != size:
        return None
    return values


def grade_array(values: list[int]) -> ColumnElement[Any]:
    return cast(literal(values, ARRAY(Integer)), ARRAY(Integer))


def grade_order(tenant_id: uuid.UUID) -> tuple[Subquery, ColumnElement[Any]]:
    """Subconsulta por variante e a chave (posições dos valores na ordem dos atributos).

    Junte com `outerjoin(sub, sub.c.variant_id == Variant.id)`; variante sem grade fica com
    lista vazia e vem antes.
    """
    sub = (
        select(
            VariantValue.variant_id.label("variant_id"),
            func.array_agg(
                aggregate_order_by(AttributeValue.position, ProductAttribute.position)
            ).label("key"),
        )
        .join(AttributeValue, AttributeValue.id == VariantValue.value_id)
        .join(Variant, Variant.id == VariantValue.variant_id)
        .join(
            ProductAttribute,
            (ProductAttribute.product_id == Variant.product_id)
            & (ProductAttribute.attribute_id == AttributeValue.attribute_id),
        )
        .where(VariantValue.tenant_id == tenant_id)
        .group_by(VariantValue.variant_id)
        .subquery()
    )
    return sub, func.coalesce(sub.c.key, grade_array([]))


async def variant_options(
    db: AsyncSession, tenant_id: uuid.UUID, variant_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[VariantOption]]:
    if not variant_ids:
        return {}
    rows = (
        await db.execute(
            select(
                VariantValue.variant_id,
                Attribute.id,
                Attribute.name,
                AttributeValue.id,
                AttributeValue.value,
                AttributeValue.swatch,
            )
            .join(AttributeValue, AttributeValue.id == VariantValue.value_id)
            .join(Attribute, Attribute.id == AttributeValue.attribute_id)
            .join(Variant, Variant.id == VariantValue.variant_id)
            .join(
                ProductAttribute,
                (ProductAttribute.product_id == Variant.product_id)
                & (ProductAttribute.attribute_id == Attribute.id),
            )
            .where(VariantValue.tenant_id == tenant_id, VariantValue.variant_id.in_(variant_ids))
            .order_by(ProductAttribute.position)
        )
    ).all()
    out: dict[uuid.UUID, list[VariantOption]] = {}
    for vid, a_id, a_name, v_id, value, swatch in rows:
        out.setdefault(vid, []).append(
            VariantOption(
                attribute_id=a_id, attribute=a_name, value_id=v_id, value=value, swatch=swatch
            )
        )
    return out
