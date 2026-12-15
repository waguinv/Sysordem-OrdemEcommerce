"""Rotas do plano para o painel (SUB-001, ADR-0040).

A API de administração para a Central (`/api/central/v1`) fica fora do contrato público:
ver `docs/integracao/central-admin.md`.
"""

from fastapi import APIRouter

from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.plans.schemas import TenantPlanOut
from sysordem_api.tenants.deps import TenantDep

router = APIRouter(tags=["planos"])

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")


@router.get(
    "/tenant/plan",
    response_model=TenantPlanOut,
    responses=error_responses(401, 403, 409),
    summary="Plano e situação da empresa ativa",
    description=(
        "Qualquer membro. Plano, situação da cobrança, prazo, limites com o uso atual e recursos "
        "incluídos. Erros que as outras rotas passam a dar por causa do plano: 402 "
        "`assinatura_bloqueada` (cadastro novo com a cobrança bloqueada), 402 `limite_do_plano` "
        "(`details`: limite, uso, maximo), 402 `recurso_fora_do_plano` (`details.recurso`) e 403 "
        "`empresa_suspensa`. Criar empresa responde 409 `teste_ja_usado` se a pessoa já é dona "
        "de uma empresa em teste."
    ),
)
async def plano(ctx: TenantDep, db: DbDep) -> TenantPlanOut:
    raise _NAO_IMPLEMENTADO
