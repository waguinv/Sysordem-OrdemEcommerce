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

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")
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
    raise _NAO_IMPLEMENTADO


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
    raise _NAO_IMPLEMENTADO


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
    raise _NAO_IMPLEMENTADO


@router.post(
    "/orders",
    response_model=OrderOut,
    status_code=201,
    dependencies=_CSRF,
    responses={
        200: {"model": OrderOut, "description": "Reenvio com a mesma `Idempotency-Key`."},
        **error_responses(401, 403, 404, 409, 422),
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
    raise _NAO_IMPLEMENTADO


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
    raise _NAO_IMPLEMENTADO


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
    raise _NAO_IMPLEMENTADO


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
    raise _NAO_IMPLEMENTADO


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
    raise _NAO_IMPLEMENTADO


@router.post(
    "/orders/{order_id}/status",
    response_model=OrderOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Avançar a expedição",
    description=(
        "Exige `pedidos.expedir`. Só para a frente: `confirmado → em_separacao → embalado → "
        "despachado → entregue`; retirada pode ir de `confirmado` ou `embalado` direto para "
        "`entregue`. Pedir o estado atual devolve o pedido. 409 `transicao_invalida`. As "
        "tarefas de separação e conferência (FUL-001) vão usar esta mesma regra."
    ),
)
async def avancar_pedido(order_id: UUID, body: StatusIn, ctx: Expedir, db: DbDep) -> OrderOut:
    raise _NAO_IMPLEMENTADO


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
async def cancelar_pedido(order_id: UUID, body: CancelIn, ctx: Cancelar, db: DbDep) -> OrderOut:
    raise _NAO_IMPLEMENTADO
