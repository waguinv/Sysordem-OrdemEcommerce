"""Rotas das automações (AUT-001, ADR-0036).

Permissões:
- `empresa.ver`: ver a configuração e as últimas entregas;
- `empresa.editar`: mudar a configuração e enviar o evento de teste.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, SettingsDep
from sysordem_api.automations import service
from sysordem_api.automations.schemas import (
    AutomationEventOut,
    AutomationEventPage,
    AutomationSettingsOut,
    AutomationSettingsUpdate,
    DeliveryStatus,
)
from sysordem_api.config import Settings
from sysordem_api.errors import AppError, error_responses
from sysordem_api.plans import service as plans
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["automacoes"])

VerEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_VER))]
EditarEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_EDITAR))]

_CSRF = [Depends(require_csrf_header)]
_ERRORS: dict[str, tuple[int, str]] = {
    "automacao_indisponivel": (409, "As automações ainda não estão disponíveis na plataforma."),
    "automacao_desligada": (409, "Ligue as automações e salve antes de enviar o teste."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
}


def _erro(e: service.AutomationError) -> AppError:
    status, message = _ERRORS[e.code]
    return AppError(status, e.code, message)


def _pronta(settings: Settings) -> bool:
    return service.Platform(
        settings.automation_webhook_url,
        settings.automation_secret.get_secret_value() if settings.automation_secret else None,
    ).ready


@router.get(
    "/automation-settings",
    response_model=AutomationSettingsOut,
    responses=error_responses(401, 403),
    summary="Automações da empresa",
    description=(
        "Exige `empresa.ver`. Empresa que nunca configurou vem desligada. `platform_ready` diz "
        "se a plataforma já tem o n8n configurado."
    ),
)
async def ver_automacoes(
    ctx: VerEmpresa, db: DbDep, settings: SettingsDep
) -> AutomationSettingsOut:
    return await service.get_settings(db, ctx.tenant_id, _pronta(settings))


@router.put(
    "/automation-settings",
    response_model=AutomationSettingsOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 422),
    summary="Alterar as automações",
    description=(
        "Exige `empresa.editar`. Troca a configuração inteira. Para ligar, informe o e-mail "
        "que recebe os avisos e ao menos um evento. Ligar exige o recurso `automacoes` no plano "
        "e a cobrança em dia (402); desligar é sempre livre."
    ),
)
async def alterar_automacoes(
    body: AutomationSettingsUpdate, ctx: EditarEmpresa, db: DbDep, settings: SettingsDep
) -> AutomationSettingsOut:
    if body.enabled:
        await plans.check(db, ctx.tenant, operational=True, feature="automacoes")
    return await service.update_settings(db, ctx.tenant_id, ctx.actor, body, _pronta(settings))


@router.post(
    "/automation-settings/test",
    response_model=AutomationEventOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409),
    summary="Enviar um evento de teste",
    description=(
        "Exige `empresa.editar`. Grava um evento `teste`, entregue pelo worker na próxima "
        "rodada. Sem n8n na plataforma: 409 `automacao_indisponivel`. Automações desligadas: "
        "409 `automacao_desligada`."
    ),
)
async def enviar_teste(ctx: EditarEmpresa, db: DbDep, settings: SettingsDep) -> AutomationEventOut:
    try:
        return await service.send_test(db, ctx.tenant_id, _pronta(settings))
    except service.AutomationError as e:
        raise _erro(e) from None


@router.get(
    "/automation-events",
    response_model=AutomationEventPage,
    responses=error_responses(401, 403, 422),
    summary="Últimas entregas ao n8n",
    description="Exige `empresa.ver`. Do mais recente para o mais antigo. Sem o conteúdo.",
)
async def listar_eventos(
    ctx: VerEmpresa,
    db: DbDep,
    status: DeliveryStatus | None = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AutomationEventPage:
    try:
        return await service.list_events(db, ctx.tenant_id, status, cursor, limit)
    except service.AutomationError as e:
        raise _erro(e) from None
