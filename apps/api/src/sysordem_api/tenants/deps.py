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
SUSPENSA = AppError(403, "empresa_suspensa", "Esta empresa está suspensa. Fale com a SysOrdem.")
SEM_PERMISSAO = AppError(403, "sem_permissao", "Você não tem permissão para esta ação.")
# ADR-0039 §7: estas permissões exigem a segunda etapa na sessão.
SENSITIVE: frozenset[Permission] = frozenset(
    {Permission.PAGAMENTOS_CONFIGURAR, Permission.MEMBROS_GERENCIAR, Permission.CLIENTES_ANONIMIZAR}
)
_MFA_MSG = "Esta ação exige a verificação em duas etapas."
MFA_ATIVAR = AppError(
    403, "mfa_obrigatorio", _MFA_MSG + " Ative em Minha conta.", {"acao": "ativar"}
)
MFA_ENTRAR = AppError(
    403, "mfa_obrigatorio", _MFA_MSG + " Entre de novo com o código.", {"acao": "entrar_de_novo"}
)


@dataclass(frozen=True)
class TenantContext:
    tenant: Tenant
    role: str
    user: User

    session_id: uuid.UUID
    request_id: str
    mfa_enabled: bool = False
    mfa_verified: bool = False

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
    if found[0].status == "SUSPENDED":  # suspensão administrativa pela Central (ADR-0040)
        raise SUSPENSA
    # Vínculo conferido: a partir daqui, toda transação da requisição roda com a empresa no RLS.
    await set_rls_context(db, current.user.id, tenant_id)
    return TenantContext(
        tenant=found[0],
        role=found[1],
        user=current.user,
        session_id=current.session.id,
        request_id=request.state.request_id,
        mfa_enabled=current.user.mfa_enabled_at is not None,
        mfa_verified=current.session.mfa_verified_at is not None,
    )


TenantDep = Annotated[TenantContext, Depends(require_tenant)]


def require_permission(
    permission: Permission,
) -> Callable[[TenantContext, Request], Awaitable[TenantContext]]:
    """Dependência de rota: exige a permissão no papel do usuário na empresa ativa (ADR-0017)."""

    async def _check(ctx: TenantDep, request: Request) -> TenantContext:
        if permission not in ctx.permissions:
            raise SEM_PERMISSAO
        if permission in SENSITIVE and request.app.state.settings.mfa_required_for_sensitive:
            if not ctx.mfa_enabled:
                raise MFA_ATIVAR
            if not ctx.mfa_verified:
                raise MFA_ENTRAR
        return ctx

    return _check
