"""Regras de empresas e vínculos. Toda consulta roda sob RLS (ADR-0016)."""

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.auth.models import UserSession
from sysordem_api.db import set_rls_context
from sysordem_api.tenants.models import Tenant, TenantMembership


async def list_for_user(db: AsyncSession, user_id: uuid.UUID) -> list[tuple[Tenant, str]]:
    """Só para rotas SEM empresa ativa: troca o contexto da sessão para "só o usuário"."""
    await set_rls_context(db, user_id)
    rows = await db.execute(
        select(Tenant, TenantMembership.role)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(TenantMembership.user_id == user_id)
        .order_by(Tenant.name)
    )
    return [(t, role) for t, role in rows.tuples()]


async def membership(
    db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID
) -> tuple[Tenant, str] | None:
    """Empresa e papel se o usuário tem vínculo. Sem vínculo, o RLS nem deixa ver a empresa.

    Só para rotas SEM empresa ativa (ou antes do TenantDep): troca o contexto da sessão
    para "só o usuário". A empresa pedida ainda não foi validada e não pode virar contexto
    do banco antes disso (regra 2 do CLAUDE.md).
    """
    await set_rls_context(db, user_id)
    row = (
        await db.execute(
            select(Tenant, TenantMembership.role)
            .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
            .where(TenantMembership.user_id == user_id, Tenant.id == tenant_id)
        )
    ).first()
    return (row[0], row[1]) if row else None


async def set_active(db: AsyncSession, session_id: uuid.UUID, tenant_id: uuid.UUID | None) -> None:
    await db.execute(
        update(UserSession).where(UserSession.id == session_id).values(active_tenant_id=tenant_id)
    )
    await db.commit()


async def create(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, name: str, slug: str
) -> Tenant:
    """Cria a empresa com o usuário como dono e a torna ativa na sessão (uma transação)."""
    tenant_id = uuid.uuid4()
    # O contexto precisa apontar para a empresa nova: as políticas só deixam inserir nela.
    await set_rls_context(db, user_id, tenant_id)
    tenant = Tenant(id=tenant_id, name=name.strip(), slug=slug)
    db.add(tenant)
    await db.flush()
    db.add(TenantMembership(tenant_id=tenant_id, user_id=user_id, role="dono"))
    await db.execute(
        update(UserSession).where(UserSession.id == session_id).values(active_tenant_id=tenant_id)
    )
    await db.commit()
    return tenant
