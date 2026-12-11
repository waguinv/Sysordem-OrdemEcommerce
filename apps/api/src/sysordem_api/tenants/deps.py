"""Empresa ativa da requisição (ADR-0016): exige sessão, empresa ativa e vínculo vigente."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from sysordem_api.audit.service import Actor
from sysordem_api.auth.deps import DbDep, SessionDep
from sysordem_api.auth.models import User
from sysordem_api.db import set_rls_context
from sysordem_api.errors import AppError
from sysordem_api.tenants import service
from sysordem_api.tenants.models import Tenant
from sysordem_api.tenants.permissions import Permission, permissions_for

SEM_EMPRESA = AppError(409, "sem_empresa_ativa", "Escolha uma empresa para continuar.")
SEM_PERMISSAO = AppError(403, "sem_permissao", "Você não tem permissão para esta ação.")


@dataclass(frozen=True)
class TenantContext:
    tenant: Tenant
    role: str
    user: User

    session_id: uuid.UUID
    request_id: str

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.tenant.id

    @property
    def permissions(self) -> frozenset[Permission]:
        return permissions_for(self.role)

    @property
    def actor(self) -> Actor:
        return Actor(user_id=self.user.id, origin="api", request_id=self.request_id)


async def require_tenant(request: Request, current: SessionDep, db: DbDep) -> TenantContext:
    tenant_id = current.session.active_tenant_id
    if tenant_id is None:
        raise SEM_EMPRESA
    found = await service.membership(db, current.user.id, tenant_id)
    if found is None:  # vínculo removido depois da escolha: limpa e pede nova escolha
        await service.set_active(db, current.session.id, None)
        raise SEM_EMPRESA
    # Vínculo conferido: a partir daqui, toda transação da requisição roda com a empresa no RLS.
    await set_rls_context(db, current.user.id, tenant_id)
    return TenantContext(
        tenant=found[0],
        role=found[1],
        user=current.user,
        session_id=current.session.id,
        request_id=request.state.request_id,
    )


TenantDep = Annotated[TenantContext, Depends(require_tenant)]


def require_permission(
    permission: Permission,
) -> Callable[[TenantContext], Awaitable[TenantContext]]:
    """Dependência de rota: exige a permissão no papel do usuário na empresa ativa (ADR-0017)."""

    async def _check(ctx: TenantDep) -> TenantContext:
        if permission not in ctx.permissions:
            raise SEM_PERMISSAO
        return ctx

    return _check
