"""Rotas de pagamentos (PAY-001, ADR-0023).

Cada loja escolhe o provedor que recebe o dinheiro (`GET /payments/providers` lista os que a
plataforma oferece). Mercado Pago é o primeiro; outros entram como adaptadores com as mesmas
rotas.

Permissões:
- `pagamentos.ver` (dono e administrador): provedores e situação da conta de recebimento;
- `pagamentos.configurar` (só o dono): conectar e desconectar o provedor;
- `pedidos.confirmar` (todos os papéis): gerar cobrança (Pix ou cartão) de um pedido;
- `pedidos.ver`: ver as cobranças do pedido;
- `pedidos.cancelar` (dono e administrador): repetir a devolução de um pagamento.

O retorno da autorização e o webhook são públicos: o primeiro vale pelo `state` de uso único,
o segundo pela assinatura do provedor.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.responses import RedirectResponse

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, OptionalSessionDep, RedisDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.payments import service
from sysordem_api.payments.registry import RuntimeDep
from sysordem_api.payments.schemas import (
    CheckoutConfigOut,
    ConnectIn,
    ConnectOut,
    PaymentAccountOut,
    PaymentCreate,
    PaymentOut,
    ProviderOut,
    RefundIn,
)
from sysordem_api.plans import service as plans
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["pagamentos"])

VerConta = Annotated[TenantContext, Depends(require_permission(Permission.PAGAMENTOS_VER))]
Configurar = Annotated[TenantContext, Depends(require_permission(Permission.PAGAMENTOS_CONFIGURAR))]
VerPedido = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_VER))]
Cobrar = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CONFIRMAR))]
Devolver = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CANCELAR))]
ProviderPath = Annotated[str, Path(pattern=r"^[a-z0-9_]{2,20}$")]

_CSRF = [Depends(require_csrf_header)]

_ERRORS = {
    "pagamentos_indisponiveis": (409, "Pagamentos online ainda não estão disponíveis."),
    "provedor_indisponivel": (422, "Este serviço de pagamento não está disponível."),
    "conta_nao_conectada": (409, "Conecte um serviço de pagamento para cobrar online."),
    "conta_expirada": (409, "A conexão com o serviço de pagamento venceu. Conecte de novo."),
    "pedido_nao_encontrado": (404, "Pedido não encontrado."),
    "pedido_nao_aguarda_pagamento": (409, "Este pedido não está aguardando pagamento."),
    "pedido_vencido": (409, "O prazo de pagamento deste pedido venceu."),
    "email_pagador_obrigatorio": (422, "Informe o e-mail de quem vai pagar."),
    "provedor_fora_do_ar": (502, "O serviço de pagamento não respondeu. Tente de novo."),
    "pagamento_nao_encontrado": (404, "Pagamento não encontrado."),
    "pedido_nao_cancelado": (409, "Só dá para devolver o pagamento de pedido cancelado."),
    "pagamento_nao_devolvivel": (409, "Este pagamento não pode ser devolvido."),
    "cartao_indisponivel": (409, "Cartão ainda não está disponível para esta loja."),
    "pagamento_em_analise": (409, "Há um pagamento com cartão em análise para este pedido."),
    "muitas_tentativas": (409, "Muitas tentativas recusadas neste pedido. Crie um novo pedido."),
    "token_ja_usado": (409, "Estes dados de cartão já foram usados. Digite o cartão de novo."),
    "pagamento_de_outra_conta": (
        409,
        "Este pagamento é de outra conta de recebimento; devolva pelo site do provedor.",
    ),
}


def _erro(e: service.PaymentError) -> AppError:
    status_code, message = _ERRORS.get(e.code, (409, "Não foi possível concluir."))
    return AppError(status_code, e.code, message, e.details)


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
async def provedores(ctx: VerConta, runtime: RuntimeDep) -> list[ProviderOut]:
    return service.list_providers(runtime)


@router.get(
    "/payments/account",
    response_model=PaymentAccountOut,
    responses=error_responses(401, 403, 409),
    summary="Conta de recebimento da loja",
    description="Exige `pagamentos.ver`. Nunca devolve tokens.",
)
async def ver_conta(ctx: VerConta, db: DbDep, runtime: RuntimeDep) -> PaymentAccountOut:
    return await service.get_account(db, runtime, ctx.tenant_id)


@router.post(
    "/payments/account/connect",
    response_model=ConnectOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 409, 422),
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
async def conectar(
    body: ConnectIn, ctx: Configurar, runtime: RuntimeDep, redis: RedisDep, db: DbDep
) -> ConnectOut:
    # Plano (ADR-0040): recurso do plano e cobrança em dia para ligar.
    await plans.check(db, ctx.tenant, operational=True, feature="pagamentos_online")
    try:
        return await service.start_connect(
            runtime, redis, ctx.tenant_id, ctx.user.id, body.provider
        )
    except service.PaymentError as e:
        raise _erro(e) from None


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
    runtime: RuntimeDep,
    redis: RedisDep,
    current: OptionalSessionDep,
    code: Annotated[str | None, Query(max_length=500)] = None,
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
    await service.disconnect(db, ctx.tenant_id, ctx.actor)


@router.get(
    "/payments/checkout-config",
    response_model=CheckoutConfigOut,
    responses=error_responses(401, 403),
    summary="O que a tela precisa para cobrar",
    description=(
        "Exige `pedidos.confirmar`. Provedor conectado, formas de pagamento disponíveis agora e a "
        "chave pública da conta (para o formulário seguro do provedor gerar o token do cartão no "
        "navegador). Sem conta conectada: `methods` vazio."
    ),
)
async def config_cobranca(ctx: Cobrar, db: DbDep, runtime: RuntimeDep) -> CheckoutConfigOut:
    return await service.checkout_config(db, runtime, ctx.tenant_id)


# ---------- cobranças do pedido ----------


@router.post(
    "/orders/{order_id}/payments",
    response_model=PaymentOut,
    status_code=201,
    dependencies=_CSRF,
    responses={
        200: {
            "model": PaymentOut,
            "description": "Pix pendente ou mesmo token de cartão: a mesma cobrança.",
        },
        **error_responses(401, 403, 404, 409, 422, 502),
    },
    summary="Gerar cobrança do pedido (Pix ou cartão de crédito)",
    description=(
        "Exige `pedidos.confirmar`. Usa o provedor que a loja conectou. Pedido em "
        "`aguardando_pagamento` (senão 409 `pedido_nao_aguarda_pagamento`); valor = total do "
        "pedido; vence junto com o pedido (`expires_at`). Enquanto houver um Pix pendente, "
        "devolve o mesmo (200), sem cobrar duas vezes. O pedido é confirmado sozinho quando o "
        "provedor avisa o pagamento (webhook conferido). 409 `conta_nao_conectada`, "
        "`conta_expirada` ou `pagamentos_indisponiveis`; 422 `email_pagador_obrigatorio`; 502 "
        "`provedor_fora_do_ar` se o provedor falhar (nada é gravado; tente de novo).\n\n"
        "**Cartão** (`method: cartao_credito`, ADR-0029): o navegador gera o token no formulário "
        "seguro do provedor (chave pública em `GET /payments/checkout-config`); a API recebe só "
        "token, bandeira e parcelas (1 a 12). Aprovado: o pedido é confirmado na hora (forma "
        "`cartao_credito`). Recusado: 201 com `status: falhou` e `failure_reason`. Em análise: "
        "`pendente` até o aviso do provedor. Mesmo token de novo devolve a mesma cobrança (200). "
        "Um Pix pendente do pedido é cancelado ao cobrar no cartão. 409 `cartao_indisponivel`, "
        "`pagamento_em_analise`, `muitas_tentativas` (5 recusas no pedido) ou `token_ja_usado` "
        "(token de outro pedido)."
    ),
)
async def gerar_cobranca(
    order_id: UUID,
    body: PaymentCreate,
    ctx: Cobrar,
    db: DbDep,
    runtime: RuntimeDep,
    response: Response,
) -> PaymentOut:
    try:
        out, created = await service.create_charge(
            db, runtime, ctx.tenant_id, ctx.actor, order_id, body
        )
    except service.PaymentError as e:
        raise _erro(e) from None
    if not created:
        response.status_code = 200
    return out


@router.get(
    "/orders/{order_id}/payments",
    response_model=list[PaymentOut],
    responses=error_responses(401, 403, 404, 409),
    summary="Cobranças do pedido",
    description="Exige `pedidos.ver`. Mais recentes primeiro. 404 `pedido_nao_encontrado`.",
)
async def listar_cobrancas(order_id: UUID, ctx: VerPedido, db: DbDep) -> list[PaymentOut]:
    try:
        return await service.list_charges(db, ctx.tenant_id, order_id)
    except service.PaymentError as e:
        raise _erro(e) from None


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
        "repetir. 404 `pagamento_nao_encontrado`; 409 `pedido_nao_cancelado`, "
        "`pagamento_nao_devolvivel`, `conta_expirada` ou `pagamento_de_outra_conta` (a loja "
        "trocou de conta: devolver pelo site do provedor); 502 `provedor_fora_do_ar` (fica "
        "`estorno_solicitado`)."
    ),
)
async def devolver(
    order_id: UUID,
    payment_id: UUID,
    body: RefundIn,
    ctx: Devolver,
    db: DbDep,
    runtime: RuntimeDep,
) -> PaymentOut:
    try:
        return await service.refund_charge(
            db, runtime, ctx.tenant_id, ctx.actor, order_id, payment_id, body.reason
        )
    except service.PaymentError as e:
        raise _erro(e) from None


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
    runtime: RuntimeDep,
    data_id: Annotated[str | None, Query(alias="data.id", max_length=100)] = None,
) -> Response:
    status_code = await service.handle_webhook(
        db,
        runtime,
        provider,
        x_signature=request.headers.get("x-signature", ""),
        x_request_id=request.headers.get("x-request-id", "")[:100],
        data_id=data_id or "",
        body=await request.body(),
        request_id=getattr(request.state, "request_id", None),
    )
    return Response(status_code=status_code)
