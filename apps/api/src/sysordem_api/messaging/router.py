"""Rotas de mensagens por WhatsApp (MSG-001, ADR-0027).

Permissões:
- `empresa.ver` / `empresa.editar`: ver e alterar o WhatsApp da loja;
- `pedidos.ver`: montar a mensagem de um pedido para o cliente.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.messaging.schemas import (
    MessagingSettingsOut,
    MessagingSettingsUpdate,
    WhatsappMessageOut,
)
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["mensagens"])

VerEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_VER))]
EditarEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_EDITAR))]
VerPedidos = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_VER))]

_CSRF = [Depends(require_csrf_header)]

# MSG-001 parte 1: as rotas respondem 501 até a parte 2.
_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")


@router.get(
    "/messaging-settings",
    response_model=MessagingSettingsOut,
    responses=error_responses(401, 403, 409),
    summary="WhatsApp da loja e modo de envio",
    description="Exige `empresa.ver`. Sem configuração: sem número e modo `link`.",
)
async def ver_configuracao(ctx: VerEmpresa, db: DbDep) -> MessagingSettingsOut:
    raise _NAO_IMPLEMENTADO


@router.patch(
    "/messaging-settings",
    response_model=MessagingSettingsOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Alterar o WhatsApp da loja",
    description=(
        "Exige `empresa.editar`. Número com DDD (10 ou 11 dígitos, aceita +55); `null` apaga. "
        "Entra na auditoria. 422 `dados_invalidos` para número inválido."
    ),
)
async def alterar_configuracao(
    body: MessagingSettingsUpdate, ctx: EditarEmpresa, db: DbDep
) -> MessagingSettingsOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/orders/{order_id}/whatsapp",
    response_model=WhatsappMessageOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Mensagem pronta para falar com o cliente sobre o pedido",
    description=(
        "Exige `pedidos.ver`. Monta no servidor o texto com número, itens, total e situação do "
        "pedido, em nome da loja (nome da marca publicada ou da empresa), e devolve o link wa.me "
        "para o WhatsApp do cliente. Nada é enviado sozinho: quem usa abre o link e toca em "
        "enviar. 404 `pedido_nao_encontrado`; 409 `cliente_sem_telefone` (pedido sem telefone "
        "do cliente)."
    ),
)
async def mensagem_do_pedido(order_id: UUID, ctx: VerPedidos, db: DbDep) -> WhatsappMessageOut:
    raise _NAO_IMPLEMENTADO
