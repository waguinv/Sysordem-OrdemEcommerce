"""Regras do cadastro por foto (AI-001, ADR-0041).

- A IA só sugere: o rascunho volta para a tela e nada entra no catálogo aqui.
- Preço e custo nunca vêm da IA (o rascunho nem tem esses campos).
- Limite da empresa: `ia_fotos_mes` do plano, contando só os rascunhos entregues.
- Teto da plataforma: soma do custo do mês (horário de Brasília) de todas as empresas.
"""

import unicodedata
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.ai.models import AiPlatformMonth, AiUsage
from sysordem_api.ai.provider import Hints, RawDraft, TokenUsage
from sysordem_api.ai.schemas import AiUsageOut, AttributeSuggestion, ProductDraftOut
from sysordem_api.catalog.models import Attribute, AttributeValue, Category
from sysordem_api.db import utcnow

KIND = "foto_produto"
MAX_HINT_CATEGORIES = 60
MAX_HINT_ATTRIBUTES = 10
MAX_HINT_VALUES = 30


def month_of(day: date) -> date:
    return day.replace(day=1)


def norm(text: str) -> str:
    """Compara nomes sem diferença de maiúsculas, acentos e espaços a mais."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(plain.casefold().split())


def _clip(text: str, size: int) -> str:
    return " ".join(text.split())[:size].strip()


# ---------- teto da plataforma ----------


async def platform_spent(db: AsyncSession, day: date) -> int:
    """Micro-dólares gastos no mês por todas as empresas (tabela da plataforma, sem RLS)."""
    q = select(AiPlatformMonth.cost_micro_usd).where(AiPlatformMonth.month == month_of(day))
    return int(await db.scalar(q) or 0)


def under_budget(spent_micro_usd: int, budget_usd: float) -> bool:
    return spent_micro_usd < round(budget_usd * 1_000_000)


# ---------- o que a empresa já tem ----------


async def load_catalog_names(
    db: AsyncSession, tenant_id: uuid.UUID
) -> tuple[list[Category], dict[Attribute, list[str]]]:
    cats = (
        await db.scalars(
            select(Category)
            .where(Category.tenant_id == tenant_id)
            .order_by(Category.name)
            .limit(MAX_HINT_CATEGORIES)
        )
    ).all()
    attrs = (
        await db.scalars(
            select(Attribute)
            .where(Attribute.tenant_id == tenant_id)
            .order_by(Attribute.name)
            .limit(MAX_HINT_ATTRIBUTES)
        )
    ).all()
    values: dict[Attribute, list[str]] = {a: [] for a in attrs}
    if attrs:
        by_id = {a.id: a for a in attrs}
        rows = await db.execute(
            select(AttributeValue.attribute_id, AttributeValue.value)
            .where(
                AttributeValue.tenant_id == tenant_id,
                AttributeValue.attribute_id.in_(list(by_id)),
            )
            .order_by(AttributeValue.attribute_id, AttributeValue.position)
        )
        for attr_id, value in rows:
            found = values[by_id[attr_id]]
            if len(found) < MAX_HINT_VALUES:
                found.append(value)
    return list(cats), values


def hints_of(cats: list[Category], attrs: dict[Attribute, list[str]]) -> Hints:
    return Hints(
        categories=[c.name for c in cats],
        attributes={a.name: v for a, v in attrs.items()},
    )


# ---------- rascunho ----------


def to_draft(
    raw: RawDraft,
    cats: list[Category],
    attrs: dict[Attribute, list[str]],
    usage: AiUsageOut,
) -> ProductDraftOut:
    """Confere e corta o que a IA devolveu e casa com os nomes que a empresa já usa."""
    cat_by_name = {norm(c.name): c for c in cats}
    attr_by_name = {norm(a.name): (a, v) for a, v in attrs.items()}

    category = _clip(raw.category or "", 60) or None
    category_id = None
    if category and (found := cat_by_name.get(norm(category))):
        category, category_id = found.name, str(found.id)

    suggestions: list[AttributeSuggestion] = []
    seen_attrs: set[str] = set()
    for item in raw.attributes:
        name = _clip(item.name, 40)
        key = norm(name)
        if not name or key in seen_attrs:
            continue
        seen_attrs.add(key)
        known = attr_by_name.get(key)
        known_values = {norm(v): v for v in known[1]} if known else {}
        values: list[str] = []
        seen_values: set[str] = set()
        for v in item.values:
            value = _clip(v, 40)
            vkey = norm(value)
            if value and vkey not in seen_values:
                seen_values.add(vkey)
                values.append(known_values.get(vkey, value))
        if not values:
            continue
        suggestions.append(
            AttributeSuggestion(
                name=known[0].name if known else name,
                attribute_id=str(known[0].id) if known else None,
                values=values[:20],
            )
        )
        if len(suggestions) == 3:
            break

    notes = [n for n in (_clip(x, 200) for x in raw.notes) if n][:5]
    return ProductDraftOut(
        name=_clip(raw.name, 120) or "Produto",
        description=raw.description.strip()[:2000],
        category=category,
        category_id=category_id,
        unit=raw.unit,
        attributes=suggestions,
        notes=notes,
        usage=usage,
    )


# ---------- registro de custo ----------


async def record(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    usage: TokenUsage,
    outcome: str,
    day: date,
) -> None:
    """Uma linha por chamada (da empresa) e a soma do mês (da plataforma), na mesma transação."""
    cost = usage.cost_micro_usd()
    now = utcnow()
    db.add(
        AiUsage(
            tenant_id=tenant_id,
            user_id=user_id,
            kind=KIND,
            model=usage.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            cache_write_tokens=usage.cache_write_tokens,
            cost_micro_usd=cost,
            outcome=outcome,
            created_at=now,
        )
    )
    stmt = insert(AiPlatformMonth).values(
        month=month_of(day), cost_micro_usd=cost, calls=1, updated_at=now
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[AiPlatformMonth.month],
            set_={
                "cost_micro_usd": AiPlatformMonth.cost_micro_usd + cost,
                "calls": AiPlatformMonth.calls + 1,
                "updated_at": now,
            },
        )
    )
    await db.commit()
