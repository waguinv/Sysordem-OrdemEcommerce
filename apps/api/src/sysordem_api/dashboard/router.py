"""Dashboard de gestão (DSH-001, ADR-0042)."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from sysordem_api.auth.deps import DbDep
from sysordem_api.dashboard import service
from sysordem_api.dashboard.schemas import DashboardOut, Periodo
from sysordem_api.errors import error_responses
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["dashboard"])

Ver = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_VER))]


@router.get(
    "/dashboard",
    response_model=DashboardOut,
    responses=error_responses(401, 403, 409, 422),
    summary="Indicadores de gestão da empresa ativa",
    description=(
        "Exige `pedidos.ver`. Vendas, receita, descontos, cancelamentos, ticket médio e "
        "clientes do período, comparados ao período anterior de mesmo tamanho; série por dia; "
        "canal, forma de pagamento, produtos mais vendidos e mapa de calor por dia da semana e "
        "hora; situação da operação agora. Custo, margem e valor em estoque só com "
        "`custos.ver`; estoque só com `estoque.ver`. Definições no ADR-0042. Datas em horário "
        "de Brasília. Sem dados pessoais de clientes."
    ),
)
async def painel(
    ctx: Ver,
    db: DbDep,
    periodo: Annotated[Periodo, Query(description="Janela de análise.")] = "30d",
) -> DashboardOut:
    perms = ctx.permissions
    return await service.dashboard(
        db,
        ctx.tenant_id,
        periodo,
        ver_custos=Permission.CUSTOS_VER in perms,
        ver_estoque=Permission.ESTOQUE_VER in perms,
        agora=datetime.now(UTC),
    )
