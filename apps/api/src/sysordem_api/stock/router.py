"""Rotas do estoque (INV-001, ADR-0019).

Permissões: `estoque.ver` para ler; `estoque.entrada` para lançar entrada; `estoque.ajustar`
para saída manual, ajuste por contagem e estorno; `custos.ver` para enviar ou ver custo.
Reservas não têm rota própria: são criadas pelos pedidos e pela loja (ORD-001).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.stock import service
from sysordem_api.stock.schemas import (
    BalancePage,
    EntryCreate,
    MovementCreate,
    MovementOut,
    MovementPage,
    MovementType,
    ReverseIn,
    WarehouseOut,
)
from sysordem_api.tenants.deps import SEM_PERMISSAO, TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["estoque"])

Ver = Annotated[TenantContext, Depends(require_permission(Permission.ESTOQUE_VER))]
Lancar = Annotated[TenantContext, Depends(require_permission(Permission.ESTOQUE_ENTRADA))]
Ajustar = Annotated[TenantContext, Depends(require_permission(Permission.ESTOQUE_AJUSTAR))]

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=100,
        pattern=r"^[A-Za-z0-9._:-]+$",
        description=(
            "Obrigatório. Gere uma por operação (ex.: UUID) e reenvie a mesma em caso de falha "
            "de rede: o movimento não é lançado duas vezes."
        ),
    ),
]

_ERRORS = {
    "deposito_nao_encontrado": (404, "Depósito não encontrado."),
    "variante_nao_encontrada": (404, "Item não encontrado no catálogo."),
    "movimento_nao_encontrado": (404, "Movimento não encontrado."),
    "saldo_insuficiente": (409, "Não há estoque disponível suficiente."),
    "chave_idempotencia_reutilizada": (
        409,
        "Essa chave já foi usada em outro lançamento. Gere uma nova.",
    ),
    "movimento_ja_estornado": (409, "Esse movimento já foi estornado."),
    "movimento_nao_estornavel": (409, "Esse tipo de movimento não se estorna por aqui."),
    "quantidade_fracionada": (422, "Esse item é contado em peças: use número inteiro."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
}


def _erro(e: service.StockError) -> AppError:
    status_code, message = _ERRORS[e.code]
    return AppError(status_code, e.code, message, e.details)


def _show_cost(ctx: TenantContext) -> bool:
    return Permission.CUSTOS_VER in ctx.permissions


_CSRF = [Depends(require_csrf_header)]
_LER = error_responses(401, 403, 409, 422)


@router.get(
    "/stock/warehouses",
    response_model=list[WarehouseOut],
    responses=_LER,
    summary="Depósitos da empresa",
    description="Exige `estoque.ver`. No MVP há um só, o *Principal*, criado automaticamente.",
)
async def listar_depositos(ctx: Ver, db: DbDep) -> list[WarehouseOut]:
    return await service.list_warehouses(db, ctx.tenant_id)


@router.get(
    "/stock/balances",
    response_model=BalancePage,
    responses=_LER,
    summary="Saldo por variante: físico, reservado e disponível",
    description=(
        "Exige `estoque.ver`. Uma linha por variante do catálogo (variante sem movimento aparece "
        "com zero), ordenada por nome do produto e ordem da grade. `q` busca em nome, SKU e "
        "código de barras. 404 `deposito_nao_encontrado`; 422 `cursor_invalido`."
    ),
)
async def listar_saldos(
    ctx: Ver,
    db: DbDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    product_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    only_available: Annotated[
        bool, Query(description="Só variantes com disponível maior que zero.")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
) -> BalancePage:
    try:
        return await service.list_balances(
            db,
            ctx.tenant_id,
            q=q,
            product_id=product_id,
            warehouse_id=warehouse_id,
            only_available=only_available,
            limit=limit,
            cursor=cursor,
        )
    except service.StockError as e:
        raise _erro(e) from None


@router.post(
    "/stock/movements",
    response_model=MovementOut,
    status_code=201,
    dependencies=_CSRF,
    responses={
        200: {"model": MovementOut, "description": "Reenvio com a mesma `Idempotency-Key`."},
        **error_responses(401, 403, 404, 409, 422),
    },
    summary="Lançar entrada, saída manual ou ajuste por contagem",
    description=(
        "Saldo e movimento mudam na mesma transação; movimento lançado não se edita, só se "
        "estorna.\n\n"
        "- `entrada`: exige `estoque.entrada`; `unit_cost` exige `custos.ver`.\n"
        "- `saida`: exige `estoque.ajustar` e motivo. Nunca deixa o físico abaixo do reservado: "
        "409 `saldo_insuficiente`, com `details` por variante.\n"
        "- `ajuste`: exige `estoque.ajustar` e motivo. Recebe a quantidade **contada**; o backend "
        "lança a diferença (contagem igual ao saldo não gera item). Contagem abaixo do reservado "
        "→ 409 `saldo_insuficiente`.\n\n"
        "Reenvio com a mesma `Idempotency-Key` devolve o movimento original (200). A mesma chave "
        "com outro conteúdo → 409 `chave_idempotencia_reutilizada`. 404 `deposito_nao_encontrado` "
        "ou `variante_nao_encontrada`; 422 `quantidade_fracionada` (unidade em peças com casas "
        "decimais)."
    ),
)
async def lancar_movimento(
    body: MovementCreate,
    ctx: Lancar,
    db: DbDep,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> MovementOut:
    perms = ctx.permissions
    if not isinstance(body, EntryCreate) and Permission.ESTOQUE_AJUSTAR not in perms:
        raise SEM_PERMISSAO
    if isinstance(body, EntryCreate) and Permission.CUSTOS_VER not in perms:
        if any(i.unit_cost is not None for i in body.items):
            raise SEM_PERMISSAO
    try:
        movement, created = await service.create_movement(
            db,
            ctx.tenant_id,
            body,
            actor=ctx.actor,
            idempotency_key=idempotency_key,
            show_cost=_show_cost(ctx),
        )
    except service.StockError as e:
        raise _erro(e) from None
    if not created:
        response.status_code = 200
    return movement


@router.get(
    "/stock/movements",
    response_model=MovementPage,
    responses=_LER,
    summary="Histórico de movimentos (mais recentes primeiro)",
    description="Exige `estoque.ver`. Filtros por variante e tipo. 422 `cursor_invalido`.",
)
async def listar_movimentos(
    ctx: Ver,
    db: DbDep,
    variant_id: UUID | None = None,
    type: MovementType | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
) -> MovementPage:
    try:
        return await service.list_movements(
            db, ctx.tenant_id, variant_id=variant_id, type_=type, limit=limit, cursor=cursor
        )
    except service.StockError as e:
        raise _erro(e) from None


@router.get(
    "/stock/movements/{movement_id}",
    response_model=MovementOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Movimento com seus itens",
    description=(
        "Exige `estoque.ver`. `unit_cost` só com `custos.ver`. 404 `movimento_nao_encontrado`."
    ),
)
async def ver_movimento(movement_id: UUID, ctx: Ver, db: DbDep) -> MovementOut:
    try:
        return await service.get_movement(db, ctx.tenant_id, movement_id, show_cost=_show_cost(ctx))
    except service.StockError as e:
        raise _erro(e) from None


@router.post(
    "/stock/movements/{movement_id}/reverse",
    response_model=MovementOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Estornar movimento",
    description=(
        "Exige `estoque.ajustar` e motivo. Lança um movimento `estorno` com os itens de sinal "
        "trocado e liga os dois; o original continua no histórico. Cada movimento é estornado uma "
        "vez só: 409 `movimento_ja_estornado`. Estorno e venda não se estornam por aqui: 409 "
        "`movimento_nao_estornavel` (venda volta pelo cancelamento ou devolução do pedido). Se o "
        "estorno deixaria o físico abaixo do reservado: 409 `saldo_insuficiente`."
    ),
)
async def estornar_movimento(
    movement_id: UUID, body: ReverseIn, ctx: Ajustar, db: DbDep
) -> MovementOut:
    try:
        return await service.reverse_movement(
            db,
            ctx.tenant_id,
            movement_id,
            reason=body.reason,
            actor=ctx.actor,
            show_cost=_show_cost(ctx),
        )
    except service.StockError as e:
        raise _erro(e) from None
