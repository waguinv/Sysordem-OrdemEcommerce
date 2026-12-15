"""Regras de empresas e vínculos. Toda consulta roda sob RLS (ADR-0016)."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import Select, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit import service as audit
from sysordem_api.audit.service import Actor, AuditAction
from sysordem_api.auth.models import User, UserSession
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.tenants.models import Tenant, TenantMembership
from sysordem_api.tenants.permissions import Permission, permissions_for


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
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    name: str,
    slug: str,
    actor: Actor,
    today: date,
) -> Tenant:
    """Cria a empresa com o usuário como dono e a torna ativa na sessão (uma transação).
    Cadastro aberto: nasce no teste grátis (ADR-0040)."""
    from sysordem_api.plans.service import start_trial  # plans importa os modelos daqui

    tenant_id = uuid.uuid4()
    # O contexto precisa apontar para a empresa nova: as políticas só deixam inserir nela.
    await set_rls_context(db, user_id, tenant_id)
    tenant = Tenant(id=tenant_id, name=name.strip(), slug=slug)
    start_trial(tenant, today)
    db.add(tenant)
    await db.flush()
    db.add(TenantMembership(tenant_id=tenant_id, user_id=user_id, role="dono"))
    await db.execute(
        update(UserSession).where(UserSession.id == session_id).values(active_tenant_id=tenant_id)
    )
    audit.record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.EMPRESA_CRIADA,
        entity_type="empresa",
        entity_id=tenant_id,
        changes={"slug": slug, "plano": tenant.plan_code, "acesso_ate": str(tenant.access_until)},
    )
    await db.commit()
    return tenant


# ---------- edição da empresa e membros (TEN-002, ADR-0017) ----------
# Estas funções rodam DEPOIS do TenantDep: o contexto do RLS já aponta para a empresa ativa.
# Mesmo assim, toda consulta filtra pela empresa (ADR-0016, "users é global").


class MemberError(Exception):
    """Regra de membros violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Member:
    user_id: uuid.UUID
    name: str
    email: str
    role: str
    joined_at: datetime


def _members_query(tenant_id: uuid.UUID) -> Select[uuid.UUID, str, str, str, datetime]:
    return (
        select(
            TenantMembership.user_id,
            User.name,
            User.email,
            TenantMembership.role,
            TenantMembership.created_at,
        )
        .join(User, User.id == TenantMembership.user_id)
        .where(TenantMembership.tenant_id == tenant_id)
    )


async def rename(db: AsyncSession, tenant_id: uuid.UUID, name: str, actor: Actor) -> Tenant:
    before = (
        await db.execute(select(Tenant.name).where(Tenant.id == tenant_id).with_for_update())
    ).scalar_one()
    tenant = (
        await db.execute(
            update(Tenant)
            .where(Tenant.id == tenant_id)
            .values(name=name.strip(), updated_at=utcnow())
            .returning(Tenant)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if tenant.name != before:
        audit.record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.EMPRESA_RENOMEADA,
            entity_type="empresa",
            entity_id=tenant_id,
            changes={"name": {"antes": before, "depois": tenant.name}},
        )
    await db.commit()
    return tenant


async def list_members(db: AsyncSession, tenant_id: uuid.UUID) -> list[Member]:
    rows = await db.execute(_members_query(tenant_id).order_by(User.name, User.email))
    return [Member(*row) for row in rows]


async def _lock_tenant_roles(
    db: AsyncSession, tenant_id: uuid.UUID, actor_id: uuid.UUID, target_id: uuid.UUID
) -> tuple[str | None, str | None, int]:
    """Trava a empresa e devolve (papel de quem age, papel do alvo, quantidade de donos).

    A trava serializa mudanças de vínculo da mesma empresa: duas pessoas não conseguem,
    ao mesmo tempo, rebaixar os dois últimos donos. Os papéis são lidos de novo depois
    da trava, porque quem age pode ter sido rebaixado entre a requisição e aqui.
    """
    await db.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
    rows = await db.execute(
        select(TenantMembership.user_id, TenantMembership.role).where(
            TenantMembership.tenant_id == tenant_id
        )
    )
    # Compreensão, não dict(rows): Result tem .keys() e o dict() o trataria como mapeamento.
    roles = {user_id: role for user_id, role in rows}
    owners = sum(1 for r in roles.values() if r == "dono")
    return roles.get(actor_id), roles.get(target_id), owners


def _actor_id(actor: Actor) -> uuid.UUID:
    if actor.user_id is None:  # gestão de membros é sempre de uma pessoa
        raise ValueError("ação de membros exige usuário")
    return actor.user_id


def _check_can_manage(actor_role: str | None, target_role: str, new_role: str | None) -> None:
    if actor_role is None or Permission.MEMBROS_GERENCIAR not in permissions_for(actor_role):
        raise MemberError("sem_permissao")
    if "dono" in (target_role, new_role) and actor_role != "dono":
        raise MemberError("sem_permissao")


async def change_role(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    target_id: uuid.UUID,
    new_role: str,
) -> Member:
    actor_id = _actor_id(actor)
    try:
        actor_role, target_role, owners = await _lock_tenant_roles(
            db, tenant_id, actor_id, target_id
        )
        if target_role is None:
            raise MemberError("membro_nao_encontrado")
        _check_can_manage(actor_role, target_role, new_role)
        if target_role == "dono" and new_role != "dono" and owners <= 1:
            raise MemberError("ultimo_dono")
        if new_role != target_role:
            await db.execute(
                update(TenantMembership)
                .where(
                    TenantMembership.tenant_id == tenant_id,
                    TenantMembership.user_id == target_id,
                )
                .values(role=new_role)
            )
            audit.record(
                db,
                tenant_id=tenant_id,
                actor=actor,
                action=AuditAction.MEMBRO_PAPEL_ALTERADO,
                entity_type="membro",
                entity_id=target_id,
                changes={"role": {"antes": target_role, "depois": new_role}},
            )
        row = (
            await db.execute(_members_query(tenant_id).where(TenantMembership.user_id == target_id))
        ).one()
        await db.commit()
    except MemberError:
        await db.rollback()
        raise
    return Member(*row)


async def remove_member(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    target_id: uuid.UUID,
    actor_session_id: uuid.UUID,
) -> None:
    """Remove o vínculo. Sair da empresa (alvo = quem age) não exige permissão."""
    actor_id = _actor_id(actor)
    try:
        actor_role, target_role, owners = await _lock_tenant_roles(
            db, tenant_id, actor_id, target_id
        )
        if target_role is None:
            raise MemberError("membro_nao_encontrado")
        if target_id != actor_id:
            _check_can_manage(actor_role, target_role, None)
        if target_role == "dono" and owners <= 1:
            raise MemberError("ultimo_dono")
        await db.execute(
            delete(TenantMembership).where(
                TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == target_id
            )
        )
        audit.record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.MEMBRO_SAIU
            if target_id == actor_id
            else AuditAction.MEMBRO_REMOVIDO,
            entity_type="membro",
            entity_id=target_id,
            changes={"role": target_role},
        )
        if target_id == actor_id:  # saiu da empresa: a sessão fica sem empresa ativa
            await db.execute(
                update(UserSession)
                .where(UserSession.id == actor_session_id)
                .values(active_tenant_id=None)
            )
        await db.commit()
    except MemberError:
        await db.rollback()
        raise
