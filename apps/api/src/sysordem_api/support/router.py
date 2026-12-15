"""Rotas do suporte padrão SysOrdem (SUP-001, ADR-0037).

Permissões:
- qualquer membro da empresa abre chamado e vê os que abriu;
- `empresa.editar` (dono e administrador) vê todos os chamados da empresa.

A rota de eventos da Central é pública e vale pela assinatura (HMAC com o segredo do
produto, janela de 300 s).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, SettingsDep
from sysordem_api.config import Settings
from sysordem_api.errors import AppError, error_responses
from sysordem_api.support import remote, service
from sysordem_api.support.schemas import (
    RemoteSupportLink,
    RemoteSupportStatus,
    SupportChannelsOut,
    SupportTicketCreate,
    SupportTicketDetail,
    SupportTicketOut,
    SupportTicketPage,
    TicketStatus,
    UnreadCount,
)
from sysordem_api.tenants.deps import TenantContext, TenantDep
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["suporte"])

_CSRF = [Depends(require_csrf_header)]
_ERRORS: dict[str, tuple[int, str]] = {
    "central_indisponivel": (
        409,
        "O suporte por chamado ainda não está disponível. Fale com a SysOrdem pelo WhatsApp.",
    ),
    "muitos_chamados": (429, "Muitos chamados em pouco tempo. Tente de novo em alguns minutos."),
    "chamado_nao_encontrado": (404, "Chamado não encontrado."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
    "remoto_indisponivel": (
        409,
        "O suporte remoto não está disponível. Abra um chamado ou fale pelo WhatsApp.",
    ),
    "remoto_fora_do_ar": (
        502,
        "O suporte remoto não respondeu. Tente de novo em instantes ou abra um chamado.",
    ),
    "remoto_recusado": (
        409,
        "Não foi possível abrir o suporte remoto. Abra um chamado ou fale pelo WhatsApp.",
    ),
    "remoto_muitos_pedidos": (
        429,
        "Muitos pedidos de suporte remoto agora. Aguarde alguns minutos.",
    ),
}


def _erro(e: service.SupportError) -> AppError:
    status, message = _ERRORS[e.code]
    return AppError(status, e.code, message)


def central(settings: Settings) -> service.Central:
    return service.central_from(settings)


def get_panel(request: Request) -> remote.RemoteSupport:
    panel: remote.RemoteSupport | None = getattr(request.app.state, "remote_support", None)
    return panel or remote.RemoteSupport(None, None)


PanelDep = Annotated[remote.RemoteSupport, Depends(get_panel)]


def _viewer(ctx: TenantContext) -> service.Viewer:
    return service.Viewer(
        ctx.tenant_id, ctx.user.id, sees_all=Permission.EMPRESA_EDITAR in ctx.permissions
    )


@router.get(
    "/support/channels",
    response_model=SupportChannelsOut,
    responses=error_responses(401, 403),
    summary="Canais do Preciso de ajuda",
    description=(
        "Qualquer membro. Diz se dá para abrir chamado (Central configurada) e traz o link do "
        "WhatsApp do suporte já preenchido."
    ),
)
async def canais(ctx: TenantDep, settings: SettingsDep, panel: PanelDep) -> SupportChannelsOut:
    out = service.channels(central(settings), settings.support_whatsapp, ctx.tenant, ctx.user.name)
    out.remote_ready = panel.ready
    return out


@router.post(
    "/support/tickets",
    response_model=SupportTicketOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429),
    summary="Abrir chamado",
    description=(
        "Qualquer membro. Grava o chamado e a entrega à SysOrdem Central na mesma transação; o "
        "worker envia assinado. Sem a Central configurada: 409 `central_indisponivel` (use o "
        "WhatsApp). Mais de 10 por pessoa por hora: 429 `muitos_chamados`. Auditado."
    ),
)
async def abrir_chamado(
    body: SupportTicketCreate, ctx: TenantDep, db: DbDep, settings: SettingsDep
) -> SupportTicketOut:
    try:
        return await service.open_ticket(
            db,
            central=central(settings),
            tenant=ctx.tenant,
            user_id=ctx.user.id,
            user_name=ctx.user.name,
            user_email=ctx.user.email,
            role=ctx.role,
            actor=ctx.actor,
            body=body,
        )
    except service.SupportError as e:
        raise _erro(e) from None


@router.get(
    "/support/tickets",
    response_model=SupportTicketPage,
    responses=error_responses(401, 403, 422),
    summary="Meus chamados",
    description=(
        "Do mais recente para o mais antigo. Quem tem `empresa.editar` vê os da empresa toda; os "
        "demais, só os que abriram. `mine=true` limita aos próprios."
    ),
)
async def listar_chamados(
    ctx: TenantDep,
    db: DbDep,
    status: TicketStatus | None = None,
    mine: bool = False,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SupportTicketPage:
    try:
        return await service.list_tickets(
            db, _viewer(ctx), status=status, mine=mine, cursor=cursor, limit=limit
        )
    except service.SupportError as e:
        raise _erro(e) from None


@router.get(
    "/support/tickets/unread",
    response_model=UnreadCount,
    responses=error_responses(401, 403),
    summary="Novidades no sino",
    description="Quantos chamados de quem consulta têm resposta ou situação nova não vista.",
)
async def novidades(ctx: TenantDep, db: DbDep) -> UnreadCount:
    return await service.unread_count(db, _viewer(ctx))


@router.get(
    "/support/tickets/{ticket_id}",
    response_model=SupportTicketDetail,
    responses=error_responses(401, 403, 404),
    summary="Detalhe do chamado",
    description=(
        "Mesma regra de visibilidade da lista; chamado de outra pessoa (sem `empresa.editar`) ou "
        "de outra empresa: 404."
    ),
)
async def ver_chamado(ticket_id: UUID, ctx: TenantDep, db: DbDep) -> SupportTicketDetail:
    try:
        return await service.get_ticket(db, _viewer(ctx), ticket_id)
    except service.SupportError as e:
        raise _erro(e) from None


@router.post(
    "/support/tickets/{ticket_id}/read",
    status_code=204,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404),
    summary="Marcar como visto",
    description="Apaga a novidade do sino. Só quem abriu; para os demais não muda nada.",
)
async def marcar_visto(ticket_id: UUID, ctx: TenantDep, db: DbDep) -> Response:
    try:
        await service.mark_read(db, _viewer(ctx), ticket_id)
    except service.SupportError as e:
        raise _erro(e) from None
    return Response(status_code=204)


@router.post(
    "/support/central/events",
    status_code=200,
    responses={
        200: {"description": "Aplicado, repetido ou mais antigo que o último (ignorado)."},
        401: {"description": "Assinatura inválida, fora da janela ou Central não configurada."},
        404: {"description": "Chamado desconhecido."},
        422: {"description": "Corpo fora do contrato `sysordem.support.event/v1`."},
    },
    summary="Eventos da SysOrdem Central",
    description=(
        "Público; vale pela assinatura (`X-SysOrdem-Timestamp` e `X-SysOrdem-Signature: "
        'sha256=HMAC(segredo, "<ts>.<corpo>")`). Tipos `status_changed` e `replied`; situações '
        "`NEW`, `IN_REVIEW` e `RESOLVED`. Idempotente pelo `event_id`."
    ),
)
async def eventos_da_central(request: Request, db: DbDep, settings: SettingsDep) -> Response:
    status_code = await service.handle_event(
        db,
        central(settings),
        timestamp=request.headers.get("x-sysordem-timestamp"),
        signature=request.headers.get("x-sysordem-signature"),
        body=await request.body(),
        request_id=getattr(request.state, "request_id", None),
    )
    return Response(status_code=status_code)


@router.post(
    "/support/remote",
    response_model=RemoteSupportLink,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 429, 502),
    summary="Iniciar suporte remoto",
    description=(
        "Qualquer membro. Pede ao SysOrdem Remote Support o link da página de suporte (RustDesk "
        "configurado; o técnico só entra com a autorização na página e o aceite no RustDesk). "
        "Pedido aberto há menos de 8 h é reaproveitado: gera outro link para o mesmo chamado e o "
        "anterior deixa de valer. O link não é guardado. Sem a integração na plataforma: 409 "
        "`remoto_indisponivel`. Painel fora do ar: 502 `remoto_fora_do_ar`. Auditado."
    ),
)
async def iniciar_suporte_remoto(ctx: TenantDep, db: DbDep, panel: PanelDep) -> RemoteSupportLink:
    try:
        return await remote.open_remote(
            db,
            panel,
            tenant=ctx.tenant,
            user_id=ctx.user.id,
            user_name=ctx.user.name,
            user_email=ctx.user.email,
            actor=ctx.actor,
        )
    except service.SupportError as e:
        raise _erro(e) from None


@router.get(
    "/support/remote/status",
    response_model=RemoteSupportStatus,
    responses=error_responses(401, 403, 409, 502),
    summary="Situação do suporte remoto",
    description=(
        "Qualquer membro. Diz se o técnico pediu acesso (`authorization_pending`), para o aviso no "
        "cartão. Sem pedido aberto (ou encerrado pelo técnico): `open=false`."
    ),
)
async def situacao_suporte_remoto(
    ctx: TenantDep, db: DbDep, panel: PanelDep
) -> RemoteSupportStatus:
    try:
        return await remote.remote_status(db, panel, ctx.tenant_id)
    except service.SupportError as e:
        raise _erro(e) from None
