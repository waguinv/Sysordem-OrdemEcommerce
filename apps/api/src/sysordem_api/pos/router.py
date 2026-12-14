"""Rotas do PDV: caixa e venda rápida (POS-001, ADR-0035).

Permissões:
- `caixa.operar` (todos os papéis): abrir, vender, sangria, suprimento e fechar o caixa;
- `caixa.conferir` (dono e administrador): esperado, diferença e histórico de caixas;
- `pedidos.ver`: recibo da venda; `pedidos.cancelar`: cancelar venda com o caixa aberto.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.pos.schemas import (
    MovementIn,
    MovementOut,
    PosCancelIn,
    PosSaleIn,
    PosSaleOut,
    SessionCloseIn,
    SessionDetailOut,
    SessionOpenIn,
    SessionOut,
    SessionPage,
)
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(prefix="/pos", tags=["pdv"])

Operar = Annotated[TenantContext, Depends(require_permission(Permission.CAIXA_OPERAR))]
Conferir = Annotated[TenantContext, Depends(require_permission(Permission.CAIXA_CONFERIR))]
VerPedido = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_VER))]
Cancelar = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CANCELAR))]

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=96,
        pattern=r"^[A-Za-z0-9._:-]+$",
        description=(
            "Obrigatório. Gere uma por ação (ex.: UUID) e reenvie a mesma em caso de falha de "
            "rede: nada é lançado duas vezes."
        ),
    ),
]

_CSRF = [Depends(require_csrf_header)]
_ERRORS: dict[str, tuple[int, str]] = {
    "caixa_fechado": (409, "Abra o caixa antes de vender."),
    "caixa_ja_aberto": (409, "Já há um caixa aberto nesta empresa."),
    "caixa_nao_encontrado": (404, "Caixa não encontrado."),
    "sangria_maior_que_o_caixa": (409, "A sangria é maior que o dinheiro esperado na gaveta."),
    "pagamento_incompleto": (409, "Os pagamentos não cobrem o total da venda."),
    "pagamento_maior_que_o_total": (409, "Os pagamentos sem dinheiro passam do total."),
    "venda_nao_encontrada": (404, "Venda do PDV não encontrada."),
    "caixa_da_venda_fechado": (409, "O caixa desta venda já fechou: faça uma devolução."),
    "chave_idempotencia_reutilizada": (409, "Esta chave já foi usada em outra ação."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
    # Do pedido (ADR-0022), na venda rápida:
    "variante_nao_encontrada": (404, "Produto não encontrado."),
    "cliente_nao_encontrado": (404, "Cliente não encontrado."),
    "lista_nao_encontrada": (404, "Lista de preço não encontrada ou desligada."),
    "variante_inativa": (409, "Há produto desativado na venda."),
    "saldo_insuficiente": (409, "Estoque insuficiente."),
    "desconto_acima_do_limite": (409, "Desconto acima do limite da equipe."),
    "abaixo_do_custo": (409, "O total fica abaixo do custo: só o dono pode vender assim."),
    "desconto_maior_que_subtotal": (409, "O desconto é maior que o valor dos produtos."),
    "quantidade_fracionada": (422, "Este produto só é vendido em quantidade inteira."),
}

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")


# ---------- caixa ----------


@router.get(
    "/session",
    response_model=SessionOut | None,
    responses=error_responses(401, 403),
    summary="Caixa aberto",
    description=(
        "Exige `caixa.operar`. `null` quando não há caixa aberto. Esperado, diferença e "
        "totais só com `caixa.conferir` (fechamento cego para a equipe)."
    ),
)
async def caixa_aberto(ctx: Operar, db: DbDep) -> SessionOut | None:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/session",
    response_model=SessionOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Abrir o caixa",
    description=(
        "Exige `caixa.operar`. Informa o troco inicial. Um caixa aberto por empresa: "
        "abrir de novo responde 409 `caixa_ja_aberto`."
    ),
)
async def abrir_caixa(body: SessionOpenIn, ctx: Operar, db: DbDep) -> SessionOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/session/movements",
    response_model=MovementOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Sangria ou suprimento",
    description=(
        "Exige `caixa.operar` e `Idempotency-Key`. Motivo obrigatório. Reenvio com a mesma "
        "chave devolve o mesmo movimento (200). Sangria maior que o dinheiro esperado: 409."
    ),
)
async def lancar_movimento(
    body: MovementIn, key: IdempotencyKey, ctx: Operar, db: DbDep, response: Response
) -> MovementOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/session/close",
    response_model=SessionOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 422),
    summary="Fechar o caixa",
    description=(
        "Exige `caixa.operar`. Informa o caixa e o dinheiro contado; o backend grava o "
        "esperado e a diferença. Caixa já fechado: devolve o mesmo (reenvio seguro)."
    ),
)
async def fechar_caixa(body: SessionCloseIn, ctx: Operar, db: DbDep) -> SessionOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/sessions",
    response_model=SessionPage,
    responses=error_responses(401, 403, 422),
    summary="Histórico de caixas",
    description="Exige `caixa.conferir`. Do mais recente para o mais antigo.",
)
async def listar_caixas(
    ctx: Conferir,
    db: DbDep,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SessionPage:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/sessions/{session_id}",
    response_model=SessionDetailOut,
    responses=error_responses(401, 403, 404),
    summary="Caixa com os movimentos",
    description="Exige `caixa.conferir`.",
)
async def ver_caixa(session_id: UUID, ctx: Conferir, db: DbDep) -> SessionDetailOut:
    raise _NAO_IMPLEMENTADO


# ---------- venda ----------


@router.post(
    "/sales",
    response_model=PosSaleOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Venda rápida no balcão",
    description=(
        "Exige `caixa.operar` e `Idempotency-Key`. Numa transação: cria o pedido de balcão "
        "(retirada), aplica preço e limites de desconto do pedido, baixa o estoque, marca "
        "como entregue e lança as formas de pagamento no caixa aberto. Em dinheiro, envie o "
        "valor entregue pelo cliente: o troco é calculado. Reenvio com a mesma chave devolve "
        "a mesma venda (200)."
    ),
)
async def vender(
    body: PosSaleIn, key: IdempotencyKey, ctx: Operar, db: DbDep, response: Response
) -> PosSaleOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/sales/{order_id}",
    response_model=PosSaleOut,
    responses=error_responses(401, 403, 404),
    summary="Recibo da venda",
    description="Exige `pedidos.ver`. Dados do recibo não fiscal (reimpressão).",
)
async def ver_venda(order_id: UUID, ctx: VerPedido, db: DbDep) -> PosSaleOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/sales/{order_id}/cancel",
    response_model=PosSaleOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Cancelar venda do PDV",
    description=(
        "Exige `pedidos.cancelar`. Só enquanto o caixa da venda estiver aberto: devolve ao "
        "estoque e lança o estorno no caixa. Caixa fechado: 409 `caixa_da_venda_fechado`. "
        "Cancelar de novo devolve a venda."
    ),
)
async def cancelar_venda(order_id: UUID, body: PosCancelIn, ctx: Cancelar, db: DbDep) -> PosSaleOut:
    raise _NAO_IMPLEMENTADO
