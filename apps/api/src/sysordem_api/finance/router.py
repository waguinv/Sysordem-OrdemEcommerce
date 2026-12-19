"""Rotas do financeiro: contas a pagar e a receber (FIN-001, ADR-0046).

Permissões (dono e administrador; a equipe não vê o financeiro):
- `financeiro.ver`: listas, detalhes e resumo;
- `financeiro.lancar`: criar conta e categoria, alterar, mudar vencimento e dar baixa;
- `financeiro.estornar`: estornar baixa e cancelar conta.
Escrever exige a assinatura em dia (402).
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.finance import service
from sysordem_api.finance.schemas import (
    EntryKind,
    FinCategoryIn,
    FinCategoryOut,
    FinEntryCancelIn,
    FinEntryCreate,
    FinEntryOut,
    FinEntryUpdate,
    FinInstallmentDetailOut,
    FinInstallmentPage,
    FinInstallmentUpdate,
    FinPaymentIn,
    FinReverseIn,
    FinSummaryOut,
    InstallmentFilter,
)
from sysordem_api.plans import service as plans
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(prefix="/finance", tags=["financeiro"])

Ver = Annotated[TenantContext, Depends(require_permission(Permission.FINANCEIRO_VER))]
Lancar = Annotated[TenantContext, Depends(require_permission(Permission.FINANCEIRO_LANCAR))]
Estornar = Annotated[TenantContext, Depends(require_permission(Permission.FINANCEIRO_ESTORNAR))]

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
    "categoria_ja_existe": (409, "Já existe uma categoria com esse nome."),
    "categoria_nao_encontrada": (404, "Categoria não encontrada para este tipo de conta."),
    "cliente_nao_encontrado": (404, "Cliente não encontrado."),
    "fornecedor_nao_encontrado": (404, "Fornecedor não encontrado."),
    "pessoa_nao_combina": (
        422,
        "Conta a receber leva cliente; conta a pagar leva fornecedor.",
    ),
    "conta_nao_encontrada": (404, "Conta não encontrada."),
    "parcela_nao_encontrada": (404, "Parcela não encontrada."),
    "baixa_nao_encontrada": (404, "Pagamento não encontrado."),
    "conta_cancelada": (409, "Esta conta foi cancelada."),
    "conta_com_baixa": (
        409,
        "Esta conta tem pagamento lançado. Estorne os pagamentos antes de cancelar.",
    ),
    "parcela_nao_aberta": (409, "Esta parcela já foi paga ou cancelada."),
    "valor_maior_que_o_saldo": (409, "O valor é maior que o que falta pagar nesta parcela."),
    "data_futura": (422, "A data do pagamento não pode ser depois de hoje."),
    "baixa_ja_estornada": (409, "Este pagamento já foi estornado."),
    "chave_idempotencia_reutilizada": (409, "Esta chave já foi usada em outra ação."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
}


def _erro(e: service.FinanceError) -> AppError:
    status_code, message = _ERRORS.get(e.code, (409, "Não foi possível concluir."))
    return AppError(status_code, e.code, message, e.details)


# ---------- leitura ----------


@router.get(
    "/summary",
    response_model=FinSummaryOut,
    responses=error_responses(401, 403),
    summary="Resumo de contas a pagar e a receber",
    description=(
        "Exige `financeiro.ver`. Vencido, vence hoje, próximos 7 e 30 dias (o que falta pagar "
        "nas parcelas abertas) e o que foi pago ou recebido no mês. Datas em horário de Brasília."
    ),
)
async def resumo(ctx: Ver, db: DbDep) -> FinSummaryOut:
    return await service.summary(db, ctx.tenant_id)


@router.get(
    "/categories",
    response_model=list[FinCategoryOut],
    responses=error_responses(401, 403),
    summary="Categorias financeiras",
    description="Exige `financeiro.ver`. Por tipo e nome.",
)
async def categorias(ctx: Ver, db: DbDep) -> list[FinCategoryOut]:
    return await service.list_categories(db, ctx.tenant_id)


@router.get(
    "/installments",
    response_model=FinInstallmentPage,
    responses=error_responses(401, 403, 422),
    summary="Parcelas (a agenda de contas)",
    description=(
        "Exige `financeiro.ver`. Ordenadas por vencimento. `status`: `abertas` (padrão), "
        "`vencidas`, `pagas`, `canceladas` ou `todas`. `q` busca na descrição, no documento e "
        "no nome do cliente ou fornecedor."
    ),
)
async def parcelas(
    ctx: Ver,
    db: DbDep,
    kind: EntryKind | None = None,
    status: InstallmentFilter = "abertas",
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    q: Annotated[str | None, Query(max_length=60)] = None,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> FinInstallmentPage:
    try:
        return await service.list_installments(
            db,
            ctx.tenant_id,
            kind=kind,
            status=status,
            date_from=date_from,
            date_to=date_to,
            q=q,
            cursor=cursor,
            limit=limit,
        )
    except service.FinanceError as e:
        raise _erro(e) from None


@router.get(
    "/installments/{installment_id}",
    response_model=FinInstallmentDetailOut,
    responses=error_responses(401, 403, 404),
    summary="Parcela com pagamentos e estornos",
    description="Exige `financeiro.ver`.",
)
async def parcela(installment_id: UUID, ctx: Ver, db: DbDep) -> FinInstallmentDetailOut:
    try:
        return await service.get_installment(db, ctx.tenant_id, installment_id)
    except service.FinanceError as e:
        raise _erro(e) from None


@router.get(
    "/entries/{entry_id}",
    response_model=FinEntryOut,
    responses=error_responses(401, 403, 404),
    summary="Conta com parcelas, pagamentos e estornos",
    description="Exige `financeiro.ver`.",
)
async def conta(entry_id: UUID, ctx: Ver, db: DbDep) -> FinEntryOut:
    try:
        return await service.get_entry(db, ctx.tenant_id, entry_id)
    except service.FinanceError as e:
        raise _erro(e) from None


# ---------- escrita ----------


@router.post(
    "/categories",
    response_model=FinCategoryOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 409, 422),
    summary="Criar categoria financeira",
    description="Exige `financeiro.lancar`. 409 `categoria_ja_existe` (ignora maiúsculas).",
)
async def criar_categoria(body: FinCategoryIn, ctx: Lancar, db: DbDep) -> FinCategoryOut:
    await plans.check(db, ctx.tenant, operational=True)
    try:
        return await service.create_category(db, ctx.tenant_id, body)
    except service.FinanceError as e:
        raise _erro(e) from None


@router.post(
    "/entries",
    response_model=FinEntryOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Lançar conta a pagar ou a receber",
    description=(
        "Exige `financeiro.lancar` e `Idempotency-Key`. Parcelas de 1 a 36, na ordem do "
        "vencimento. Reenvio com a mesma chave devolve a mesma conta (200)."
    ),
)
async def criar_conta(
    body: FinEntryCreate, ctx: Lancar, db: DbDep, response: Response, key: IdempotencyKey
) -> FinEntryOut:
    await plans.check(db, ctx.tenant, operational=True)
    try:
        out, created = await service.create_entry(db, ctx.tenant_id, ctx.actor, body, key)
    except service.FinanceError as e:
        raise _erro(e) from None
    if not created:
        response.status_code = 200
    return out


@router.patch(
    "/entries/{entry_id}",
    response_model=FinEntryOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Alterar dados da conta",
    description=(
        "Exige `financeiro.lancar`. Só os campos enviados mudam; `null` limpa categoria, "
        "cliente, fornecedor, documento e observação. Valor e parcelas não mudam."
    ),
)
async def alterar_conta(
    entry_id: UUID, body: FinEntryUpdate, ctx: Lancar, db: DbDep
) -> FinEntryOut:
    await plans.check(db, ctx.tenant, operational=True)
    try:
        return await service.update_entry(db, ctx.tenant_id, ctx.actor, entry_id, body)
    except service.FinanceError as e:
        raise _erro(e) from None


@router.post(
    "/entries/{entry_id}/cancel",
    response_model=FinEntryOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Cancelar conta",
    description=(
        "Exige `financeiro.estornar` e motivo. Só sem pagamento em vigor (409 "
        "`conta_com_baixa`). A conta e as parcelas continuam no histórico."
    ),
)
async def cancelar_conta(
    entry_id: UUID, body: FinEntryCancelIn, ctx: Estornar, db: DbDep
) -> FinEntryOut:
    await plans.check(db, ctx.tenant, operational=True)
    try:
        return await service.cancel_entry(db, ctx.tenant_id, ctx.actor, entry_id, body)
    except service.FinanceError as e:
        raise _erro(e) from None


@router.patch(
    "/installments/{installment_id}",
    response_model=FinInstallmentDetailOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Mudar o vencimento da parcela",
    description="Exige `financeiro.lancar`. Só parcela aberta.",
)
async def alterar_parcela(
    installment_id: UUID, body: FinInstallmentUpdate, ctx: Lancar, db: DbDep
) -> FinInstallmentDetailOut:
    await plans.check(db, ctx.tenant, operational=True)
    try:
        return await service.update_installment(db, ctx.tenant_id, ctx.actor, installment_id, body)
    except service.FinanceError as e:
        raise _erro(e) from None


@router.post(
    "/installments/{installment_id}/payments",
    response_model=FinInstallmentDetailOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Dar baixa (pagar ou receber)",
    description=(
        "Exige `financeiro.lancar` e `Idempotency-Key`. Pode ser parcial. 409 "
        "`valor_maior_que_o_saldo` (detalhe `remaining`), 409 `parcela_nao_aberta`, 422 "
        "`data_futura`. Reenvio com a mesma chave não paga de novo (200)."
    ),
)
async def dar_baixa(
    installment_id: UUID,
    body: FinPaymentIn,
    ctx: Lancar,
    db: DbDep,
    response: Response,
    key: IdempotencyKey,
) -> FinInstallmentDetailOut:
    await plans.check(db, ctx.tenant, operational=True)
    try:
        out, created = await service.pay(db, ctx.tenant_id, ctx.actor, installment_id, body, key)
    except service.FinanceError as e:
        raise _erro(e) from None
    if not created:
        response.status_code = 200
    return out


@router.post(
    "/payments/{payment_id}/reverse",
    response_model=FinInstallmentDetailOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Estornar um pagamento",
    description=(
        "Exige `financeiro.estornar` e motivo. Lança o estorno (nada é apagado) e a parcela "
        "volta a aberta. Cada pagamento só se estorna uma vez (409 `baixa_ja_estornada`)."
    ),
)
async def estornar(
    payment_id: UUID, body: FinReverseIn, ctx: Estornar, db: DbDep
) -> FinInstallmentDetailOut:
    await plans.check(db, ctx.tenant, operational=True)
    try:
        return await service.reverse(db, ctx.tenant_id, ctx.actor, payment_id, body)
    except service.FinanceError as e:
        raise _erro(e) from None
