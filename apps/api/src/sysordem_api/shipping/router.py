"""Rotas do frete (SHP-001 parte A, ADR-0032).

Permissões:
- `empresa.ver`: provedores e situação da conta de frete; ver o CEP de origem;
- `pagamentos.configurar` (só o dono): conectar e desconectar (a parte B gasta saldo da carteira);
- `empresa.editar`: CEP de origem;
- `pedidos.expedir` (todos os papéis): cotar frete.

O retorno da autorização é público e vale pelo `state` de uso único.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import RedirectResponse

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, OptionalSessionDep, RedisDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.plans import service as plans
from sysordem_api.shipping import service
from sysordem_api.shipping.registry import ShippingDep
from sysordem_api.shipping.schemas import (
    QuoteIn,
    QuoteOut,
    ShippingAccountOut,
    ShippingConnectIn,
    ShippingConnectOut,
    ShippingProviderOut,
    ShippingSettingsOut,
    ShippingSettingsUpdate,
)
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["frete"])

VerEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_VER))]
EditarEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_EDITAR))]
Configurar = Annotated[TenantContext, Depends(require_permission(Permission.PAGAMENTOS_CONFIGURAR))]
Expedir = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_EXPEDIR))]
ProviderPath = Annotated[str, Path(pattern=r"^[a-z0-9_]{2,20}$")]

_CSRF = [Depends(require_csrf_header)]
_ERRORS: dict[str, tuple[int, str]] = {
    "frete_indisponivel": (409, "Cotação de frete ainda não está disponível."),
    "provedor_indisponivel": (422, "Este serviço de frete não está disponível."),
    "conta_nao_conectada": (409, "Conecte o serviço de frete em Configurações."),
    "conta_expirada": (409, "A conexão com o serviço de frete venceu. Conecte de novo."),
    "origem_nao_configurada": (409, "Informe o CEP de origem em Configurações > Frete."),
    "pedido_nao_encontrado": (404, "Pedido não encontrado."),
    "pedido_de_retirada": (409, "Pedido de retirada não tem frete."),
    "pedido_sem_cep": (409, "O pedido não tem CEP de entrega."),
    "pedido_sem_volumes": (409, "Feche os volumes na expedição para cotar com o peso real."),
    "volumes_sem_medidas": (409, "Informe peso, altura, largura e comprimento de cada volume."),
    "provedor_recusou": (422, "O serviço de frete recusou os dados da cotação."),
    "provedor_fora_do_ar": (502, "O serviço de frete não respondeu. Tente de novo."),
}


def _erro(e: service.ShippingError) -> AppError:
    status_code, message = _ERRORS.get(e.code, (409, "Não foi possível concluir."))
    return AppError(status_code, e.code, message, e.details)


@router.get(
    "/shipping/providers",
    response_model=list[ShippingProviderOut],
    responses=error_responses(401, 403),
    summary="Provedores de frete que a loja pode conectar",
    description="Exige `empresa.ver`. Lista vazia quando a plataforma não configurou nenhum.",
)
async def provedores_frete(ctx: VerEmpresa, runtime: ShippingDep) -> list[ShippingProviderOut]:
    return service.list_providers(runtime)


@router.get(
    "/shipping/account",
    response_model=ShippingAccountOut,
    responses=error_responses(401, 403),
    summary="Conta de frete da loja",
    description="Exige `empresa.ver`. Nunca devolve tokens.",
)
async def conta_frete(ctx: VerEmpresa, db: DbDep, runtime: ShippingDep) -> ShippingAccountOut:
    return await service.get_account(db, runtime, ctx.tenant_id)


@router.post(
    "/shipping/account/connect",
    response_model=ShippingConnectOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 409, 422),
    summary="Conectar o provedor de frete (1 clique)",
    description=(
        "Exige `pagamentos.configurar` (só o dono). Devolve o endereço de autorização do "
        "provedor; depois de autorizar, ele volta para `/shipping/{provider}/callback`. "
        "Conectar de novo troca a conta. 409 `frete_indisponivel`; 422 `provedor_indisponivel`."
    ),
)
async def conectar_frete(
    body: ShippingConnectIn, ctx: Configurar, redis: RedisDep, runtime: ShippingDep, db: DbDep
) -> ShippingConnectOut:
    await plans.check(db, ctx.tenant, operational=True, feature="frete_integrado")
    try:
        return await service.start_connect(
            runtime, redis, ctx.tenant_id, ctx.user.id, body.provider
        )
    except service.ShippingError as e:
        raise _erro(e) from None


@router.get(
    "/shipping/{provider}/callback",
    status_code=303,
    responses={
        303: {"description": "Volta para o painel com `?frete=conectado` ou `?frete=erro`."}
    },
    summary="Retorno do provedor de frete após autorizar",
    description=(
        "Público. Vale só com o `state` de `connect` (uso único, 10 minutos, ligado à empresa, ao "
        "provedor e ao usuário da sessão). Troca o `code` pelos tokens, cifra e grava. Falha "
        "volta com `?frete=erro&motivo=<código>`, sem detalhes do provedor."
    ),
)
async def retorno_frete(
    provider: ProviderPath,
    request: Request,
    db: DbDep,
    redis: RedisDep,
    runtime: ShippingDep,
    current: OptionalSessionDep,
    code: Annotated[str | None, Query(max_length=2000)] = None,
    state: Annotated[str | None, Query(max_length=200)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> RedirectResponse:
    url = await service.finish_connect(
        db,
        runtime,
        redis,
        provider,
        current.user.id if current else None,
        code=code,
        state=state,
        error=error,
        request_id=getattr(request.state, "request_id", None),
    )
    return RedirectResponse(url, status_code=303)


@router.delete(
    "/shipping/account",
    status_code=204,
    dependencies=_CSRF,
    responses=error_responses(401, 403),
    summary="Desconectar o provedor de frete",
    description="Exige `pagamentos.configurar`. Apaga os tokens. Repetir não muda nada.",
)
async def desconectar_frete(ctx: Configurar, db: DbDep) -> None:
    await service.disconnect(db, ctx.tenant_id, ctx.actor)


@router.get(
    "/shipping-settings",
    response_model=ShippingSettingsOut,
    responses=error_responses(401, 403),
    summary="Origem do frete",
    description="Exige `empresa.ver`.",
)
async def ver_origem(ctx: VerEmpresa, db: DbDep) -> ShippingSettingsOut:
    return await service.get_settings(db, ctx.tenant_id)


@router.patch(
    "/shipping-settings",
    response_model=ShippingSettingsOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 422),
    summary="Alterar a origem do frete",
    description="Exige `empresa.editar`. CEP com 8 dígitos (com ou sem hífen).",
)
async def alterar_origem(
    body: ShippingSettingsUpdate, ctx: EditarEmpresa, db: DbDep
) -> ShippingSettingsOut:
    return await service.update_settings(db, ctx.tenant_id, ctx.actor, body)


@router.post(
    "/shipping/quotes",
    response_model=QuoteOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 502),
    summary="Cotar frete",
    description=(
        "Exige `pedidos.expedir`. Cotação livre por CEP de destino e volumes. Não grava nada. "
        "409 `conta_nao_conectada`, `conta_expirada`, `origem_nao_configurada`; 422 "
        "`provedor_recusou`; 502 `provedor_fora_do_ar`."
    ),
)
async def cotar(body: QuoteIn, ctx: Expedir, db: DbDep, runtime: ShippingDep) -> QuoteOut:
    try:
        return await service.quote(db, runtime, ctx.tenant_id, body)
    except service.ShippingError as e:
        raise _erro(e) from None


@router.get(
    "/orders/{order_id}/shipping-quotes",
    response_model=QuoteOut,
    responses=error_responses(401, 403, 404, 409, 422, 502),
    summary="Cotar o frete do pedido",
    description=(
        "Exige `pedidos.expedir`. Usa o CEP de entrega do pedido e os volumes fechados na "
        "expedição; valor declarado = subtotal. 409 `pedido_de_retirada`, `pedido_sem_cep`, "
        "`pedido_sem_volumes`, `volumes_sem_medidas` (com a lista) e os da cotação livre."
    ),
)
async def cotar_pedido(order_id: UUID, ctx: Expedir, db: DbDep, runtime: ShippingDep) -> QuoteOut:
    try:
        return await service.quote_order(db, runtime, ctx.tenant_id, order_id)
    except service.ShippingError as e:
        raise _erro(e) from None
