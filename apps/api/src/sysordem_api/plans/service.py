"""Regras de plano e cobrança (SUB-001, ADR-0040).

A situação é calculada a cada pedido, nunca vem do navegador. O limite só recusa o que AUMENTA
o uso; nada em andamento é cortado. Pedido da loja virtual nunca é recusado por plano."""

import calendar
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.access.models import TenantInvite
from sysordem_api.ai.models import AiUsage
from sysordem_api.catalog.models import Product
from sysordem_api.errors import AppError
from sysordem_api.orders.models import Order
from sysordem_api.plans.models import Plan
from sysordem_api.plans.schemas import (
    FEATURES,
    LIMIT_KEYS,
    TRIAL_DAYS,
    BillingSituation,
    Feature,
    LimitKey,
    LimitOut,
    TenantPlanOut,
)
from sysordem_api.tenants.models import Tenant, TenantMembership

FUSO = ZoneInfo("America/Sao_Paulo")
TRIAL_PLAN = "teste"
DEFAULT_PLAN = "padrao"

BLOQUEADA = AppError(
    402,
    "assinatura_bloqueada",
    "A assinatura está em atraso. Cadastros novos ficam bloqueados até o pagamento; a loja "
    "continua vendendo. Fale com a SysOrdem para regularizar.",
)
TESTE_USADO = AppError(
    409,
    "teste_ja_usado",
    "Você já usa o teste grátis em outra empresa. Fale com a SysOrdem para contratar um plano.",
)
_LIMIT_NAMES = {
    "produtos": "produtos ativos",
    "usuarios": "usuários",
    "pedidos_mes": "pedidos no mês",
    "ia_fotos_mes": "fotos analisadas pela IA no mês",
}


def today() -> date:
    return datetime.now(FUSO).date()


def month_start(day: date) -> datetime:
    return datetime(day.year, day.month, 1, tzinfo=FUSO)


def add_months(day: date, months: int) -> date:
    """Mesmo dia N meses depois; em mês mais curto, o último dia dele (31/01 + 1 = 28 ou 29/02)."""
    total = day.month - 1 + months
    year, month = day.year + total // 12, total % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True)
class Billing:
    situation: BillingSituation
    grace_until: date | None
    days_left: int | None


def billing(tenant: Tenant, day: date) -> Billing:
    """ACTIVE: sem prazo ou dentro dele. GRACE: venceu, na tolerância. BLOCKED: passou da
    tolerância, ou a Central bloqueou."""
    until = tenant.access_until
    grace_until = until + timedelta(days=tenant.grace_days) if until else None
    days_left = max((until - day).days, 0) if until else None
    if tenant.blocked_by_central:
        return Billing("BLOCKED", grace_until, days_left)
    if until is None or day <= until:
        return Billing("ACTIVE", grace_until, days_left)
    if grace_until is not None and day <= grace_until:
        return Billing("GRACE", grace_until, days_left)
    return Billing("BLOCKED", grace_until, days_left)


def start_trial(tenant: Tenant, day: date) -> None:
    tenant.plan_code = TRIAL_PLAN
    tenant.trial = True
    tenant.access_until = day + timedelta(days=TRIAL_DAYS)
    tenant.grace_days = 0


# ---------- uso ----------


async def count_usage(
    db: AsyncSession, tenant_id: uuid.UUID, key: LimitKey, day: date, *, pending_invites: bool
) -> int:
    """Conta com o RLS da empresa já aplicado (o filtro por empresa é redundante de propósito)."""
    if key == "produtos":
        q = select(func.count()).where(Product.tenant_id == tenant_id, Product.status == "ativo")
        return int(await db.scalar(q) or 0)
    if key == "usuarios":
        q = select(func.count()).where(TenantMembership.tenant_id == tenant_id)
        used = int(await db.scalar(q) or 0)
        if pending_invites:
            q = select(func.count()).where(
                TenantInvite.tenant_id == tenant_id,
                TenantInvite.accepted_at.is_(None),
                TenantInvite.revoked_at.is_(None),
                TenantInvite.expires_at > func.now(),
            )
            used += int(await db.scalar(q) or 0)
        return used
    if key == "ia_fotos_mes":
        # Só o rascunho entregue conta (ADR-0041 §5): foto recusada ou erro da IA não.
        q = select(func.count()).where(
            AiUsage.tenant_id == tenant_id,
            AiUsage.kind == "foto_produto",
            AiUsage.outcome == "ok",
            AiUsage.created_at >= month_start(day),
        )
        return int(await db.scalar(q) or 0)
    q = select(func.count()).where(
        Order.tenant_id == tenant_id, Order.created_at >= month_start(day)
    )
    return int(await db.scalar(q) or 0)


async def usage(db: AsyncSession, tenant_id: uuid.UUID, day: date) -> dict[str, int]:
    return {k: await count_usage(db, tenant_id, k, day, pending_invites=False) for k in LIMIT_KEYS}


async def plan_of(db: AsyncSession, tenant: Tenant) -> Plan:
    plan = await db.get(Plan, tenant.plan_code)
    if plan is None:  # a chave estrangeira impede; defesa para não liberar tudo por engano
        raise AppError(500, "plano_invalido", "Plano da empresa não encontrado.")
    return plan


def limit_of(plan: Plan, key: LimitKey) -> int | None:
    value = (plan.limits or {}).get(key)
    return int(value) if value is not None else None


# ---------- regras ----------


def ensure_operational(tenant: Tenant, day: date) -> None:
    if billing(tenant, day).situation == "BLOCKED":
        raise BLOQUEADA


def ensure_feature(plan: Plan, feature: Feature) -> None:
    if feature not in (plan.features or []):
        raise AppError(
            402,
            "recurso_fora_do_plano",
            "Este recurso não faz parte do seu plano. Fale com a SysOrdem para mudar de plano.",
            {"recurso": feature},
        )


async def ensure_slot(
    db: AsyncSession, tenant: Tenant, plan: Plan, key: LimitKey, day: date
) -> None:
    maximum = limit_of(plan, key)
    if maximum is None:
        return
    used = await count_usage(db, tenant.id, key, day, pending_invites=key == "usuarios")
    if used >= maximum:
        raise AppError(
            402,
            "limite_do_plano",
            f"Seu plano permite até {maximum} {_LIMIT_NAMES[key]}. "
            "Fale com a SysOrdem para mudar de plano.",
            {"limite": key, "uso": used, "maximo": maximum},
        )


async def check(
    db: AsyncSession,
    tenant: Tenant,
    *,
    operational: bool = False,
    feature: Feature | None = None,
    slot: LimitKey | None = None,
) -> None:
    day = today()
    if operational:
        ensure_operational(tenant, day)
    if feature is None and slot is None:
        return
    plan = await plan_of(db, tenant)
    if feature is not None:
        ensure_feature(plan, feature)
    if slot is not None:
        await ensure_slot(db, tenant, plan, slot, day)


async def ensure_seat_on_accept(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """No aceite do convite: o convite já ocupava a vaga; aqui só os membros contam."""
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        return
    plan = await plan_of(db, tenant)
    maximum = limit_of(plan, "usuarios")
    if maximum is None:
        return
    used = await count_usage(db, tenant_id, "usuarios", today(), pending_invites=False)
    if used >= maximum:
        raise AppError(
            402,
            "limite_do_plano",
            f"A empresa já tem os {maximum} usuários que o plano permite. "
            "Peça ao dono para falar com a SysOrdem.",
            {"limite": "usuarios", "uso": used, "maximo": maximum},
        )


async def ensure_can_create_tenant(
    db: AsyncSession, user_id: uuid.UUID, day: date, *, one_trial: bool = True
) -> None:
    """Cadastro aberto: no máximo uma empresa em teste por dono; com uma empresa bloqueada
    por atraso, não abre outra. Lê os vínculos do próprio usuário (RLS `vinculos_ler`)."""
    rows = (
        await db.scalars(
            select(Tenant)
            .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
            .where(TenantMembership.user_id == user_id, TenantMembership.role == "dono")
        )
    ).all()
    for tenant in rows:
        if one_trial and tenant.trial:
            raise TESTE_USADO
        if billing(tenant, day).situation == "BLOCKED":
            raise BLOQUEADA


async def tenant_plan(db: AsyncSession, tenant: Tenant) -> TenantPlanOut:
    day = today()
    plan = await plan_of(db, tenant)
    info = billing(tenant, day)
    used = await usage(db, tenant.id, day)
    return TenantPlanOut(
        plan_code=plan.code,
        plan_name=plan.name,
        trial=tenant.trial,
        situation=info.situation,
        access_until=tenant.access_until,
        grace_until=info.grace_until,
        days_left=info.days_left,
        limits=[LimitOut(key=k, used=used[k], max=limit_of(plan, k)) for k in LIMIT_KEYS],
        features=[f for f in FEATURES if f in (plan.features or [])],
    )
