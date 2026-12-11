"""Empresa ativa da requisição (ADR-0016): exige sessão, empresa ativa e vínculo vigente."""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends

from sysordem_api.auth.deps import DbDep, SessionDep
from sysordem_api.auth.models import User
from sysordem_api.db import set_rls_context
from sysordem_api.errors import AppError
from sysordem_api.tenants import service
from sysordem_api.tenants.models import Tenant

SEM_EMPRESA = AppError(409, "sem_empresa_ativa", "Escolha uma empresa para continuar.")


@dataclass(frozen=True)
class TenantContext:
    tenant: Tenant
    role: str
    user: User

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.tenant.id


async def require_tenant(current: SessionDep, db: DbDep) -> TenantContext:
    tenant_id = current.session.active_tenant_id
    if tenant_id is None:
        raise SEM_EMPRESA
    found = await service.membership(db, current.user.id, tenant_id)
    if found is None:  # vínculo removido depois da escolha: limpa e pede nova escolha
        await service.set_active(db, current.session.id, None)
        raise SEM_EMPRESA
    # Vínculo conferido: a partir daqui, toda transação da requisição roda com a empresa no RLS.
    await set_rls_context(db, current.user.id, tenant_id)
    return TenantContext(tenant=found[0], role=found[1], user=current.user)


TenantDep = Annotated[TenantContext, Depends(require_tenant)]
