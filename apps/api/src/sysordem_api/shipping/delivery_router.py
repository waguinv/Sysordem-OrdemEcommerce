"""Rotas das formas de entrega da loja (SHP-002, ADR-0034).

Permissões:
- `empresa.ver`: ver a configuração, as faixas de CEP e os serviços da transportadora;
- `empresa.editar`: mudar a configuração e as faixas;
- `pedidos.criar`: calcular as opções de entrega para um CEP.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.shipping import delivery_service as service
from sysordem_api.shipping.delivery_schemas import (
    CarrierServicesOut,
    DeliveryOptionsIn,
    DeliveryOptionsOut,
    DeliverySettingsOut,
    DeliverySettingsUpdate,
    DeliveryZoneIn,
    DeliveryZoneOut,
)
from sysordem_api.shipping.registry import ShippingDep
from sysordem_api.shipping.service import ShippingError
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["entrega"])

VerEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_VER))]
EditarEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_EDITAR))]
CriarPedido = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CRIAR))]

_CSRF = [Depends(require_csrf_header)]
_ERRORS: dict[str, tuple[int, str]] = {
    "frete_indisponivel": (409, "Cotação de frete ainda não está disponível."),
    "conta_nao_conectada": (409, "Conecte o serviço de frete em Configurações."),
    "conta_expirada": (409, "A conexão com o serviço de frete venceu. Conecte de novo."),
    "provedor_fora_do_ar": (502, "O serviço de frete não respondeu. Tente de novo."),
    "faixa_nao_encontrada": (404, "Faixa de entrega não encontrada."),
    "faixa_sobreposta": (409, "Esta faixa de CEP cruza com outra faixa ativa."),
    "limite_de_faixas": (409, "Limite de faixas de entrega atingido."),
}


def _erro(e: ShippingError) -> AppError:
    status_code, message = _ERRORS.get(e.code, (409, "Não foi possível concluir."))
    return AppError(status_code, e.code, message, e.details)


@router.get(
    "/delivery-settings",
    response_model=DeliverySettingsOut,
    responses=error_responses(401, 403),
    summary="Formas de entrega da loja",
    description="Exige `empresa.ver`. Empresa que nunca configurou vem com tudo desligado.",
)
async def ver_formas_de_entrega(ctx: VerEmpresa, db: DbDep) -> DeliverySettingsOut:
    return await service.get_settings(db, ctx.tenant_id)


@router.put(
    "/delivery-settings",
    response_model=DeliverySettingsOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 422),
    summary="Alterar as formas de entrega",
    description=(
        "Exige `empresa.editar`. Troca a configuração inteira (envie o formulário todo). "
        "Frete grátis com valor mínimo precisa dizer a quais tipos se aplica."
    ),
)
async def alterar_formas_de_entrega(
    body: DeliverySettingsUpdate, ctx: EditarEmpresa, db: DbDep
) -> DeliverySettingsOut:
    return await service.update_settings(db, ctx.tenant_id, ctx.actor, body)


@router.get(
    "/delivery-settings/carrier-services",
    response_model=CarrierServicesOut,
    responses=error_responses(401, 403, 409, 502),
    summary="Serviços da transportadora conectada",
    description=(
        "Exige `empresa.ver`. Lista os serviços do provedor conectado, para a loja escolher "
        "quais mostrar. 409 `frete_indisponivel`, `conta_nao_conectada`, `conta_expirada`; "
        "502 `provedor_fora_do_ar`."
    ),
)
async def servicos_da_transportadora(
    ctx: VerEmpresa, db: DbDep, runtime: ShippingDep
) -> CarrierServicesOut:
    try:
        return await service.carrier_services(db, runtime, ctx.tenant_id)
    except ShippingError as e:
        raise _erro(e) from None


@router.get(
    "/delivery-zones",
    response_model=list[DeliveryZoneOut],
    responses=error_responses(401, 403),
    summary="Faixas de CEP da entrega própria",
    description="Exige `empresa.ver`. Em ordem de CEP inicial.",
)
async def listar_faixas(ctx: VerEmpresa, db: DbDep) -> list[DeliveryZoneOut]:
    return await service.list_zones(db, ctx.tenant_id)


@router.post(
    "/delivery-zones",
    status_code=201,
    response_model=DeliveryZoneOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Criar faixa de CEP",
    description=(
        "Exige `empresa.editar`. 409 `faixa_sobreposta` (com a faixa que já cobre parte do "
        "intervalo) e `limite_de_faixas` (até 100)."
    ),
)
async def criar_faixa(body: DeliveryZoneIn, ctx: EditarEmpresa, db: DbDep) -> DeliveryZoneOut:
    try:
        return await service.create_zone(db, ctx.tenant_id, ctx.actor, body)
    except ShippingError as e:
        raise _erro(e) from None


@router.put(
    "/delivery-zones/{zone_id}",
    response_model=DeliveryZoneOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Alterar faixa de CEP",
    description="Exige `empresa.editar`. 404 `faixa_nao_encontrada`; 409 `faixa_sobreposta`.",
)
async def alterar_faixa(
    zone_id: UUID, body: DeliveryZoneIn, ctx: EditarEmpresa, db: DbDep
) -> DeliveryZoneOut:
    try:
        return await service.update_zone(db, ctx.tenant_id, ctx.actor, zone_id, body)
    except ShippingError as e:
        raise _erro(e) from None


@router.delete(
    "/delivery-zones/{zone_id}",
    status_code=204,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404),
    summary="Remover faixa de CEP",
    description="Exige `empresa.editar`. 404 `faixa_nao_encontrada`.",
)
async def remover_faixa(zone_id: UUID, ctx: EditarEmpresa, db: DbDep) -> None:
    try:
        await service.delete_zone(db, ctx.tenant_id, ctx.actor, zone_id)
    except ShippingError as e:
        raise _erro(e) from None


@router.post(
    "/delivery-options",
    response_model=DeliveryOptionsOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 422),
    summary="Calcular as opções de entrega",
    description=(
        "Exige `pedidos.criar`. Monta as opções que a loja oferece para o CEP, com preço, prazo "
        "e frete grátis calculados no servidor. Problema na transportadora não é erro: as opções "
        "dela somem e `carrier_status` diz o motivo."
    ),
)
async def calcular_opcoes(
    body: DeliveryOptionsIn, ctx: CriarPedido, db: DbDep, runtime: ShippingDep
) -> DeliveryOptionsOut:
    return await service.options(db, runtime, ctx.tenant_id, body)
