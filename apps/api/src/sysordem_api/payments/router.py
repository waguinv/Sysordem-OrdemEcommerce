"""Rotas de pagamentos (PAY-001, ADR-0023).

Cada loja escolhe o provedor que recebe o dinheiro (`GET /payments/providers` lista os que a
plataforma oferece). Mercado Pago é o primeiro; outros entram como adaptadores com as mesmas
rotas.

Permissões:
- `pagamentos.ver` (dono e administrador): provedores e situação da conta de recebimento;
- `pagamentos.configurar` (só o dono): conectar e desconectar o provedor;
- `pedidos.confirmar` (todos os papéis): gerar cobrança Pix de um pedido;
- `pedidos.ver`: ver as cobranças do pedido;
- `pedidos.cancelar` (dono e administrador): repetir a devolução de um pagamento.

O retorno da autorização e o webhook são públicos: o primeiro vale pelo `state` de uso único,
o segundo pela assinatura do provedor.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.payments.schemas import (
    ConnectIn,
    ConnectOut,
    PaymentAccountOut,
    PaymentCreate,
    PaymentOut,
    ProviderOut,
    RefundIn,
)
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["pagamentos"])

VerConta = Annotated[TenantContext, Depends(require_permission(Permission.PAGAMENTOS_VER))]
Configurar = Annotated[TenantContext, Depends(require_permission(Permission.PAGAMENTOS_CONFIGURAR))]
VerPedido = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_VER))]
Cobrar = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CONFIRMAR))]
Devolver = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CANCELAR))]
ProviderPath = Annotated[str, Path(pattern=r"^[a-z0-9_]{2,20}$")]

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")
_CSRF = [Depends(require_csrf_header)]


# ---------- provedores e conta de recebimento ----------


@router.get(
    "/payments/providers",
    response_model=list[ProviderOut],
    responses=error_responses(401, 403, 409),
    summary="Provedores de pagamento que a loja pode escolher",
    description=(
        "Exige `pagamentos.ver`. Só os provedores que a plataforma já configurou; lista vazia "
        "quando nenhum está disponível."
    ),
)
async def provedores(ctx: VerConta) -> list[ProviderOut]:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/payments/account",
    response_model=PaymentAccountOut,
    responses=error_responses(401, 403, 409),
    summary="Conta de recebimento da loja",
    description="Exige `pagamentos.ver`. Nunca devolve tokens.",
)
async def ver_conta(ctx: VerConta, db: DbDep) -> PaymentAccountOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/payments/account/connect",
    response_model=ConnectOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Conectar o provedor escolhido (1 clique)",
    description=(
        "Exige `pagamentos.configurar` (só o dono). Devolve o endereço de autorização do "
        "provedor (OAuth com PKCE). Depois de autorizar, o provedor volta para "
        "`/payments/{provider}/callback`, que grava a conexão e leva o navegador para a tela de "
        "pagamentos do painel. Conectar de novo (mesmo ou outro provedor) troca a conta; Pix "
        "pendente da conta anterior deixa de valer. 409 `pagamentos_indisponiveis` se a "
        "plataforma não tem provedor configurado; 422 `provedor_indisponivel` se o escolhido "
        "não está na lista."
    ),
)
async def conectar(body: ConnectIn, ctx: Configurar, db: DbDep) -> ConnectOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/payments/{provider}/callback",
    status_code=303,
    responses={303: {"description": "Volta para o painel com `?mp=conectado` ou `?mp=erro`."}},
    summary="Retorno do provedor após autorizar",
    description=(
        "Público (chamado pelo navegador vindo do provedor). Vale só com o `state` gerado em "
        "`connect`: uso único, 10 minutos, ligado à empresa, ao provedor e ao usuário que pediu "
        "(que precisa ser o da sessão). Troca o `code` pelos tokens, cifra e grava. Qualquer "
        "falha volta para o painel com `?mp=erro&motivo=<código>`, sem detalhes do provedor."
    ),
)
async def retorno_provedor(
    provider: ProviderPath,
    request: Request,
    db: DbDep,
    code: Annotated[str | None, Query(max_length=500)] = None,
    state: Annotated[str | None, Query(max_length=200)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> None:
    raise _NAO_IMPLEMENTADO


@router.delete(
    "/payments/account",
    status_code=204,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409),
    summary="Desconectar o provedor",
    description=(
        "Exige `pagamentos.configurar`. Apaga os tokens; novas cobranças passam a responder 409 "
        "`conta_nao_conectada`. Pix pendente deixa de valer (vira `cancelado`): sem token não "
        "há como conferir. Repetir não muda nada."
    ),
)
async def desconectar(ctx: Configurar, db: DbDep) -> None:
    raise _NAO_IMPLEMENTADO


# ---------- cobranças do pedido ----------


@router.post(
    "/orders/{order_id}/payments",
    response_model=PaymentOut,
    status_code=201,
    dependencies=_CSRF,
    responses={
        200: {"model": PaymentOut, "description": "Já havia um Pix pendente: o mesmo."},
        **error_responses(401, 403, 404, 409, 422, 502),
    },
    summary="Gerar cobrança Pix do pedido",
    description=(
        "Exige `pedidos.confirmar`. Usa o provedor que a loja conectou. Pedido em "
        "`aguardando_pagamento` (senão 409 `pedido_nao_aguarda_pagamento`); valor = total do "
        "pedido; vence junto com o pedido (`expires_at`). Enquanto houver um Pix pendente, "
        "devolve o mesmo (200), sem cobrar duas vezes. O pedido é confirmado sozinho quando o "
        "provedor avisa o pagamento (webhook conferido). 409 `conta_nao_conectada`, "
        "`conta_expirada` ou `pagamentos_indisponiveis`; 422 `email_pagador_obrigatorio`; 502 "
        "`provedor_fora_do_ar` se o provedor falhar (nada é gravado; tente de novo)."
    ),
)
async def gerar_cobranca(order_id: UUID, body: PaymentCreate, ctx: Cobrar, db: DbDep) -> PaymentOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/orders/{order_id}/payments",
    response_model=list[PaymentOut],
    responses=error_responses(401, 403, 404, 409),
    summary="Cobranças do pedido",
    description="Exige `pedidos.ver`. Mais recentes primeiro. 404 `pedido_nao_encontrado`.",
)
async def listar_cobrancas(order_id: UUID, ctx: VerPedido, db: DbDep) -> list[PaymentOut]:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/orders/{order_id}/payments/{payment_id}/refund",
    response_model=PaymentOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422, 502),
    summary="Devolver o pagamento (pedido cancelado)",
    description=(
        "Exige `pedidos.cancelar` e motivo. Só para pedido `cancelado` com pagamento "
        "`aprovado` ou `estorno_solicitado` (devolução que falhou antes): pede a devolução total "
        "ao provedor. Cancelar um pedido pago já pede a devolução sozinho; esta rota é para "
        "repetir. 404 `pagamento_nao_encontrado`; 409 `pedido_nao_cancelado` ou "
        "`pagamento_nao_devolvivel`; 502 `provedor_fora_do_ar` (fica `estorno_solicitado`)."
    ),
)
async def devolver(
    order_id: UUID, payment_id: UUID, body: RefundIn, ctx: Devolver, db: DbDep
) -> PaymentOut:
    raise _NAO_IMPLEMENTADO


# ---------- webhook ----------


@router.post(
    "/webhooks/{provider}",
    status_code=200,
    responses={
        200: {"description": "Recebido (ou repetido, ou de cobrança desconhecida: ignorado)."},
        401: {"description": "Assinatura inválida, fora da janela ou provedor não configurado."},
        502: {"description": "Provedor indisponível ao conferir: ele reenvia depois."},
    },
    summary="Avisos do provedor de pagamento",
    description=(
        "Público; vale pela assinatura do provedor (no Mercado Pago: `x-signature`, "
        "`x-request-id` e `data.id`, HMAC-SHA256 com a assinatura secreta da aplicação da "
        "SysOrdem). Repetição é ignorada. O corpo nunca é usado como verdade: a cobrança é "
        "consultada no provedor com o token da empresa dona da conta, e só então o pedido é "
        "confirmado (forma de pagamento `pix`). Pago depois de o pedido ser cancelado: devolve "
        "o dinheiro automaticamente."
    ),
)
async def webhook(
    provider: ProviderPath,
    request: Request,
    db: DbDep,
    data_id: Annotated[str | None, Query(alias="data.id", max_length=100)] = None,
) -> None:
    raise _NAO_IMPLEMENTADO
