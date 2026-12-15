"""Rotas de pedidos (ORD-001, ADR-0022).

Permissões:
- `pedidos.ver`, `pedidos.criar`, `pedidos.confirmar`, `pedidos.expedir`: todos os papéis;
- `pedidos.desconto` (dono e administrador): desconto acima do limite da equipe;
- `pedidos.cancelar` (dono e administrador);
- `pedidos.abaixo_custo` (só o dono): fechar com total líquido abaixo do custo;
- `empresa.editar`: configuração de prazos e limite de desconto.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.orders import service
from sysordem_api.orders.schemas import (
    CancelIn,
    Channel,
    ConfirmIn,
    OrderCreate,
    OrderOut,
    OrderPage,
    OrderSettingsOut,
    OrderSettingsUpdate,
    OrderStatus,
    OrderUpdate,
    StatusIn,
)
from sysordem_api.payments import service as payments
from sysordem_api.payments.registry import RuntimeDep
from sysordem_api.plans import service as plans
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["pedidos"])

Ver = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_VER))]
Criar = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CRIAR))]
Confirmar = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CONFIRMAR))]
Expedir = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_EXPEDIR))]
Cancelar = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CANCELAR))]
VerEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_VER))]
EditarEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_EDITAR))]

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=100,
        pattern=r"^[A-Za-z0-9._:-]+$",
        description=(
            "Obrigatório. Gere uma por pedido (ex.: UUID) e reenvie a mesma em caso de falha de "
            "rede: o pedido não é criado duas vezes."
        ),
    ),
]

_ERRORS = {
    "pedido_nao_encontrado": (404, "Pedido não encontrado."),
    "variante_nao_encontrada": (404, "Produto não encontrado."),
    "cliente_nao_encontrado": (404, "Cliente não encontrado."),
    "endereco_nao_encontrado": (404, "Endereço de entrega não encontrado."),
    "lista_nao_encontrada": (404, "Lista de preço não encontrada ou desligada."),
    "variante_inativa": (409, "Há produto desativado no pedido."),
    "saldo_insuficiente": (409, "Estoque insuficiente."),
    "desconto_acima_do_limite": (409, "Desconto acima do limite da equipe."),
    "abaixo_do_custo": (409, "O total fica abaixo do custo: só o dono pode fechar assim."),
    "desconto_maior_que_subtotal": (409, "O desconto é maior que o valor dos produtos."),
    "pedido_fechado": (409, "Pedido já fechado: cancele e faça outro."),
    "transicao_invalida": (409, "Esta ação não vale para o estado atual do pedido."),
    "use_a_expedicao": (409, "Este pedido tem tarefa de expedição: avance pela expedição."),
    "pedido_vencido": (409, "O prazo de pagamento venceu e o pedido foi cancelado."),
    "chave_idempotencia_reutilizada": (409, "Esta chave já foi usada em outro pedido."),
    "quantidade_fracionada": (422, "Este produto só é vendido em quantidade inteira."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
}


def _erro(e: service.OrderError) -> AppError:
    status_code, message = _ERRORS[e.code]
    return AppError(status_code, e.code, message, e.details)


def _ve_documento(ctx: TenantContext) -> bool:
    return Permission.CLIENTES_DOCUMENTO in ctx.permissions


_CSRF = [Depends(require_csrf_header)]

_ERROS_FECHAR = (
    "404 `variante_nao_encontrada`, `cliente_nao_encontrado` ou `endereco_nao_encontrado`; "
    "409 `variante_inativa`, `saldo_insuficiente` (com `details` por variante), "
    "`desconto_acima_do_limite` (equipe passou do limite da empresa; `details.limit`), "
    "`abaixo_do_custo` (só o dono fecha abaixo do custo) ou `desconto_maior_que_subtotal`; "
    "422 `quantidade_fracionada`."
)


# A configuração vem antes de /orders/{order_id} para não ser lida como id.
@router.get(
    "/order-settings",
    response_model=OrderSettingsOut,
    responses=error_responses(401, 403, 409),
    summary="Prazos de pagamento e limite de desconto da equipe",
    description=(
        "Exige `empresa.ver`. Padrões: loja 30 min, balcão/WhatsApp/manual 24 h (1440 min), "
        "desconto da equipe até 10%."
    ),
)
async def ver_configuracao(ctx: VerEmpresa, db: DbDep) -> OrderSettingsOut:
    return await service.get_settings(db, ctx.tenant_id)


@router.patch(
    "/order-settings",
    response_model=OrderSettingsOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Alterar prazos e limite de desconto",
    description=(
        "Exige `empresa.editar`. Prazos de 5 min a 7 dias (limite da reserva). Vale para os "
        "próximos pedidos fechados. Entra na auditoria."
    ),
)
async def alterar_configuracao(
    body: OrderSettingsUpdate, ctx: EditarEmpresa, db: DbDep
) -> OrderSettingsOut:
    return await service.update_settings(db, ctx.tenant_id, ctx.actor, body)


@router.get(
    "/orders",
    response_model=OrderPage,
    responses=error_responses(401, 403, 409, 422),
    summary="Pedidos, mais recentes primeiro",
    description=(
        "Exige `pedidos.ver`. Filtros por estado, canal e cliente; `q` busca pelo número ou "
        "pelo nome do cliente. Pedidos aguardando pagamento com prazo vencido já aparecem "
        "cancelados. 422 `cursor_invalido`."
    ),
)
async def listar_pedidos(
    ctx: Ver,
    db: DbDep,
    status: OrderStatus | None = None,
    channel: Channel | None = None,
    customer_id: UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
) -> OrderPage:
    try:
        return await service.list_orders(
            db,
            ctx.tenant_id,
            status=status,
            channel=channel,
            customer_id=customer_id,
            q=q,
            limit=limit,
            cursor=cursor,
        )
    except service.OrderError as e:
        raise _erro(e) from None


@router.post(
    "/orders",
    response_model=OrderOut,
    status_code=201,
    dependencies=_CSRF,
    responses={
        200: {"model": OrderOut, "description": "Reenvio com a mesma `Idempotency-Key`."},
        **error_responses(401, 402, 403, 404, 409, 422),
    },
    summary="Criar pedido (orçamento ou já fechado)",
    description=(
        "Exige `pedidos.criar`. Com `close: false` nasce `rascunho` (orçamento): sem reserva, "
        "preço recalculado a cada leitura. Com `close: true` fecha na hora, como em "
        "`POST /orders/{id}/close`. O preço é sempre do backend (lista do cliente, atacado, "
        "varejo; ADR-0020). Reenvio com a mesma `Idempotency-Key` devolve o pedido original "
        "(200); a mesma chave com outro conteúdo → 409 `chave_idempotencia_reutilizada`. "
        + _ERROS_FECHAR
    ),
)
async def criar_pedido(
    body: OrderCreate,
    ctx: Criar,
    db: DbDep,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> OrderOut:
    await plans.check(db, ctx.tenant, slot="pedidos_mes")  # 402 `limite_do_plano`
    try:
        out, created = await service.create_order(
            db, ctx.tenant_id, ctx.actor, ctx.permissions, body, idempotency_key
        )
    except service.OrderError as e:
        raise _erro(e) from None
    if not created:
        response.status_code = 200
    return out


@router.get(
    "/orders/{order_id}",
    response_model=OrderOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Pedido com itens, valores e histórico",
    description=(
        "Exige `pedidos.ver`. Em rascunho, os preços são recalculados na leitura. 404 "
        "`pedido_nao_encontrado`."
    ),
)
async def ver_pedido(order_id: UUID, ctx: Ver, db: DbDep) -> OrderOut:
    try:
        return await service.get_order(
            db, ctx.tenant_id, order_id, show_document=_ve_documento(ctx)
        )
    except service.OrderError as e:
        raise _erro(e) from None


@router.patch(
    "/orders/{order_id}",
    response_model=OrderOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Alterar orçamento",
    description=(
        "Exige `pedidos.criar`. Só em `rascunho`: 409 `pedido_fechado` nos outros estados "
        "(cancele e faça outro). `items` substitui a lista. 404 `pedido_nao_encontrado`, "
        "`cliente_nao_encontrado` ou `endereco_nao_encontrado`."
    ),
)
async def alterar_pedido(order_id: UUID, body: OrderUpdate, ctx: Criar, db: DbDep) -> OrderOut:
    try:
        return await service.update_order(
            db, ctx.tenant_id, ctx.actor, order_id, body, show_document=_ve_documento(ctx)
        )
    except service.OrderError as e:
        raise _erro(e) from None


@router.post(
    "/orders/{order_id}/close",
    response_model=OrderOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Fechar: travar preço e reservar estoque",
    description=(
        "Exige `pedidos.criar`. `rascunho → aguardando_pagamento`. Na mesma transação: calcula "
        "o preço, confere desconto e custo, copia cliente, endereço e itens para o pedido e "
        "reserva o estoque com o prazo do canal. Fechar de novo devolve o pedido (repetir não "
        "reserva duas vezes). 409 `pedido_fechado` se não estiver em rascunho nem já "
        "aguardando. " + _ERROS_FECHAR
    ),
)
async def fechar_pedido(order_id: UUID, ctx: Criar, db: DbDep) -> OrderOut:
    try:
        return await service.close_order(db, ctx.tenant_id, ctx.actor, ctx.permissions, order_id)
    except service.OrderError as e:
        raise _erro(e) from None


@router.post(
    "/orders/{order_id}/confirm",
    response_model=OrderOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Confirmar pagamento recebido",
    description=(
        "Exige `pedidos.confirmar`. `aguardando_pagamento → confirmado`: baixa o estoque "
        "reservado (movimento `venda`, ADR-0019) e registra a forma de pagamento. Confirmar de "
        "novo devolve o pedido. Passou de `expires_at`: o pedido é cancelado pelo sistema e a "
        "resposta é 409 `pedido_vencido`. 409 `transicao_invalida` em outros estados. "
        "Pagamento online confirma pelo webhook do PSP (PAY-001), pelo mesmo serviço."
    ),
)
async def confirmar_pedido(order_id: UUID, body: ConfirmIn, ctx: Confirmar, db: DbDep) -> OrderOut:
    try:
        return await service.confirm_order(
            db, ctx.tenant_id, ctx.actor, order_id, body, show_document=_ve_documento(ctx)
        )
    except service.OrderError as e:
        raise _erro(e) from None


@router.post(
    "/orders/{order_id}/status",
    response_model=OrderOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Avançar a expedição",
    description=(
        "Exige `pedidos.expedir`. Só para a frente: `confirmado → em_separacao → embalado → "
        "despachado → entregue`; retirada pode ir de `confirmado` ou `embalado` direto para "
        "`entregue`. Pedir o estado atual devolve o pedido. 409 `transicao_invalida`; 409 "
        "`use_a_expedicao` para `em_separacao`/`embalado` com tarefa de expedição aberta "
        "(ADR-0030) e para `despachado`/`entregue` com a tarefa embalada (romaneio ou código "
        "de retirada, ADR-0031); entregue direto cancela a tarefa aberta."
    ),
)
async def avancar_pedido(order_id: UUID, body: StatusIn, ctx: Expedir, db: DbDep) -> OrderOut:
    try:
        return await service.advance_order(
            db, ctx.tenant_id, ctx.actor, order_id, body, show_document=_ve_documento(ctx)
        )
    except service.OrderError as e:
        raise _erro(e) from None


@router.post(
    "/orders/{order_id}/cancel",
    response_model=OrderOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Cancelar pedido",
    description=(
        "Exige `pedidos.cancelar` (dono e administrador) e motivo. Rascunho e aguardando "
        "pagamento: libera a reserva. Confirmado, em separação ou embalado: devolve o estoque "
        "com um estorno da venda (o pagamento é devolvido fora daqui até o PAY-001). "
        "Despachado ou entregue não cancela: 409 `transicao_invalida` (devolução é P1). "
        "Cancelar de novo devolve o pedido."
    ),
)
async def cancelar_pedido(
    order_id: UUID, body: CancelIn, ctx: Cancelar, db: DbDep, runtime: RuntimeDep
) -> OrderOut:
    try:
        out = await service.cancel_order(
            db, ctx.tenant_id, ctx.actor, order_id, body, show_document=_ve_documento(ctx)
        )
    except service.OrderError as e:
        raise _erro(e) from None
    # Pedido pago pelo provedor: pede a devolução já (o que falhar fica para repetir).
    await payments.push_refunds(db, runtime, ctx.tenant_id, order_id, ctx.actor)
    return out
