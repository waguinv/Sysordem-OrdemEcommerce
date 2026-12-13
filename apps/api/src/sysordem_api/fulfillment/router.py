"""Rotas da expedição (FUL-001, ADR-0030 e ADR-0031).

Permissões:
- `pedidos.expedir` (todos os papéis): fila, separar, ler, registrar falta, conferir, devolver à
  separação e fechar volumes; ver a configuração; romaneio e entrega por código de retirada;
- `pedidos.cancelar` (dono e administrador): decidir a falta;
- `empresa.editar`: ligar ou desligar a leitura obrigatória.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.fulfillment import dispatch, service
from sysordem_api.fulfillment.schemas import (
    CancelManifestIn,
    ConfirmItemIn,
    DecisionIn,
    DispatchIn,
    FulfillmentSettingsOut,
    FulfillmentSettingsUpdate,
    ManifestCreate,
    ManifestOut,
    ManifestScanIn,
    ManifestStatus,
    ManifestSummary,
    PackIn,
    PickupIn,
    ReturnIn,
    ScanIn,
    ShortageIn,
    Stage,
    StartIn,
    TaskOut,
    TaskSummary,
)
from sysordem_api.payments import service as payments
from sysordem_api.payments.registry import RuntimeDep
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["expedicao"])

Expedir = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_EXPEDIR))]
Gestor = Annotated[TenantContext, Depends(require_permission(Permission.PEDIDOS_CANCELAR))]
EditarEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_EDITAR))]

_CSRF = [Depends(require_csrf_header)]
_ERRORS: dict[str, tuple[int, str]] = {
    "tarefa_nao_encontrada": (404, "Tarefa de expedição não encontrada."),
    "item_nao_encontrado": (404, "Item não encontrado nesta tarefa."),
    "transicao_invalida": (409, "Esta ação não vale para o estado atual da tarefa."),
    "tarefa_com_outra_pessoa": (409, "Outra pessoa está com esta tarefa."),
    "item_errado": (409, "Este código não é de um item desta tarefa."),
    "quantidade_excedida": (409, "Quantidade acima do que falta neste item."),
    "leitura_obrigatoria": (409, "Leia o código do item: a leitura é obrigatória nesta loja."),
    "separacao_incompleta": (409, "Separe ou registre a falta de todos os itens antes."),
    "conferencia_incompleta": (409, "Confira todos os itens antes de fechar os volumes."),
    "romaneio_nao_encontrado": (404, "Romaneio não encontrado."),
    "volume_nao_encontrado": (409, "Este código não é de nenhum volume embalado desta loja."),
    "pedido_de_retirada": (409, "Pedido de retirada não sai em romaneio."),
    "pedido_nao_embalado": (409, "Este pedido não está embalado."),
    "volume_em_outro_romaneio": (409, "Este volume já está em outro romaneio."),
    "romaneio_vazio": (409, "Leia ao menos um volume antes de confirmar a saída."),
    "volumes_faltando": (409, "Faltam volumes de pedidos deste romaneio."),
    "codigo_nao_encontrado": (404, "Código de retirada não encontrado ou já usado."),
}


def _erro(e: service.FulfillmentError) -> AppError:
    status_code, message = _ERRORS.get(e.code, (409, "Não foi possível concluir."))
    return AppError(status_code, e.code, message, e.details)


_T = "/fulfillment/tasks/{task_id}"
_ACAO = error_responses(401, 403, 404, 409, 422)


@router.get(
    "/fulfillment-settings",
    response_model=FulfillmentSettingsOut,
    responses=error_responses(401, 403),
    summary="Configuração da expedição",
    description="Exige `pedidos.expedir`. Sem configuração: leitura obrigatória.",
)
async def ver_configuracao(ctx: Expedir, db: DbDep) -> FulfillmentSettingsOut:
    return await service.get_settings(db, ctx.tenant_id)


@router.patch(
    "/fulfillment-settings",
    response_model=FulfillmentSettingsOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 422),
    summary="Ligar ou desligar a leitura obrigatória",
    description="Exige `empresa.editar`. Fica na auditoria.",
)
async def alterar_configuracao(
    body: FulfillmentSettingsUpdate, ctx: EditarEmpresa, db: DbDep
) -> FulfillmentSettingsOut:
    return await service.update_settings(db, ctx.tenant_id, ctx.actor, body)


@router.get(
    "/fulfillment/tasks",
    response_model=list[TaskSummary],
    responses=error_responses(401, 403, 422),
    summary="Fila da expedição",
    description=(
        "Exige `pedidos.expedir`. Tarefas abertas, retirada primeiro e depois a confirmação mais "
        "antiga. `stage`: `separar` (a_separar, separando), `conferir` (a_conferir, conferindo), "
        "`decidir` (com_falta), `despachar` (embalado: esperando romaneio ou o cliente). Sem "
        "`stage`: todas em andamento (separar, conferir, decidir). Até 200."
    ),
)
async def fila(
    ctx: Expedir, db: DbDep, stage: Annotated[Stage | None, Query()] = None
) -> list[TaskSummary]:
    return await service.queue(db, ctx.tenant_id, stage)


@router.get(
    _T,
    response_model=TaskOut,
    responses=error_responses(401, 403, 404),
    summary="Tarefa com itens, faltas e volumes",
    description="Exige `pedidos.expedir`. 404 `tarefa_nao_encontrada` (ou de outra empresa).",
)
async def ver_tarefa(task_id: UUID, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.get_task(db, ctx.tenant_id, task_id)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.get(
    "/orders/{order_id}/fulfillment",
    response_model=TaskOut,
    responses=error_responses(401, 403, 404),
    summary="Tarefa de expedição do pedido",
    description=(
        "Exige `pedidos.expedir`. 404 `tarefa_nao_encontrada` se o pedido não tem tarefa (ainda "
        "não confirmado, ou confirmado antes da expedição existir)."
    ),
)
async def tarefa_do_pedido(order_id: UUID, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.task_for_order(db, ctx.tenant_id, order_id)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/start-picking",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Começar a separar",
    description=(
        "Exige `pedidos.expedir`. `a_separar → separando`, atribuída a quem pediu; o pedido vai "
        "para `em_separacao`. Já separando com a mesma pessoa: devolve a tarefa. Com outra: 409 "
        "`tarefa_com_outra_pessoa`, a menos que `take_over: true`. 409 `transicao_invalida` em "
        "outro estado."
    ),
)
async def comecar_separacao(task_id: UUID, body: StartIn, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.start_picking(db, ctx.tenant_id, ctx.actor, task_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/scans",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Ler um código (separação ou conferência)",
    description=(
        "Exige `pedidos.expedir` e ser quem está com a tarefa (`separando` ou `conferindo`). O "
        "código vale como EAN, código interno ou SKU de uma variante da tarefa e soma `quantity` "
        "ao separado (ou conferido). 409 `item_errado` (código que não é da tarefa) ou "
        "`quantidade_excedida`: a leitura errada fica gravada. 409 `tarefa_com_outra_pessoa`, "
        "`transicao_invalida`."
    ),
)
async def ler(task_id: UUID, body: ScanIn, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.scan(db, ctx.tenant_id, ctx.actor, task_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/items/{{item_id}}/confirm",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Confirmar item sem ler (leitura não obrigatória)",
    description=(
        "Exige `pedidos.expedir`. Só com a leitura obrigatória desligada (senão 409 "
        "`leitura_obrigatoria`). Fica marcado como confirmação manual. Mesmas regras da leitura."
    ),
)
async def confirmar_item(
    task_id: UUID, item_id: UUID, body: ConfirmItemIn, ctx: Expedir, db: DbDep
) -> TaskOut:
    try:
        return await service.confirm_item(db, ctx.tenant_id, ctx.actor, task_id, item_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/shortages",
    response_model=TaskOut,
    status_code=201,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Registrar falta na separação",
    description=(
        "Exige `pedidos.expedir` e estar separando. Quantidade até o que falta separar no item "
        "(senão 409 `quantidade_excedida`). Não mexe no estoque: o gestor decide depois de "
        "terminar a separação."
    ),
)
async def registrar_falta(task_id: UUID, body: ShortageIn, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.add_shortage(db, ctx.tenant_id, ctx.actor, task_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/finish-picking",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Terminar a separação",
    description=(
        "Exige `pedidos.expedir` e ser quem está separando. Cada item precisa estar separado ou "
        "com falta registrada (409 `separacao_incompleta`). Sem falta: `a_conferir`. Com falta: "
        "`com_falta`, esperando a decisão do gestor."
    ),
)
async def terminar_separacao(task_id: UUID, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.finish_picking(db, ctx.tenant_id, ctx.actor, task_id)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/decision",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422, 502),
    summary="Decidir a falta (gestor)",
    description=(
        "Exige `pedidos.cancelar` (dono e administrador) e tarefa `com_falta`. "
        "`aguardar_reposicao`: zera as faltas e a tarefa volta para `a_separar` (o que já foi "
        "separado continua). `cancelar_pedido`: cancela o pedido (estorno da venda e devolução do "
        "pagamento online, ADR-0022/0023) e lança saída de estoque com o que faltou, na mesma "
        "transação. Tudo na auditoria."
    ),
)
async def decidir_falta(
    task_id: UUID, body: DecisionIn, ctx: Gestor, db: DbDep, runtime: RuntimeDep
) -> TaskOut:
    try:
        out = await service.decide(db, ctx.tenant_id, ctx.actor, task_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None
    if body.decision == "cancelar_pedido":  # pedido pago online: pede a devolução já
        await payments.push_refunds(db, runtime, ctx.tenant_id, out.order_id, ctx.actor)
    return out


@router.post(
    f"{_T}/start-checking",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Começar a conferir",
    description=(
        "Exige `pedidos.expedir`. `a_conferir → conferindo`, atribuída a quem pediu. Mesmas "
        "regras de `start-picking` para outra pessoa."
    ),
)
async def comecar_conferencia(task_id: UUID, body: StartIn, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.start_checking(db, ctx.tenant_id, ctx.actor, task_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/return-to-picking",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Devolver à separação (divergência na conferência)",
    description=(
        "Exige `pedidos.expedir`, com motivo, em `a_conferir` ou `conferindo`. Zera separado e "
        "conferido; a tarefa volta para `a_separar`. Fica na auditoria."
    ),
)
async def devolver_a_separacao(task_id: UUID, body: ReturnIn, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.return_to_picking(db, ctx.tenant_id, ctx.actor, task_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_T}/pack",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Fechar volumes",
    description=(
        "Exige `pedidos.expedir` e ser quem está conferindo. Só com 100% conferido (409 "
        "`conferencia_incompleta`). De 1 a 20 volumes, peso e medidas opcionais. A tarefa fica "
        "`embalado` e o pedido também."
    ),
)
async def fechar_volumes(task_id: UUID, body: PackIn, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await service.pack(db, ctx.tenant_id, ctx.actor, task_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


# ---------- romaneio (ADR-0031 §2) ----------

_M = "/fulfillment/manifests/{manifest_id}"


@router.post(
    "/fulfillment/manifests",
    status_code=201,
    response_model=ManifestOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 422),
    summary="Abrir romaneio",
    description="Lista do que sai com uma transportadora ou entregador. Exige `pedidos.expedir`.",
)
async def abrir_romaneio(body: ManifestCreate, ctx: Expedir, db: DbDep) -> ManifestOut:
    return await dispatch.create_manifest(db, ctx.tenant_id, ctx.actor, body)


@router.get(
    "/fulfillment/manifests",
    response_model=list[ManifestSummary],
    responses=error_responses(401, 403, 422),
    summary="Romaneios",
    description="Mais recentes primeiro (até 100). Filtro por estado. Exige `pedidos.expedir`.",
)
async def romaneios(
    ctx: Expedir, db: DbDep, status: Annotated[ManifestStatus | None, Query()] = None
) -> list[ManifestSummary]:
    return await dispatch.list_manifests(db, ctx.tenant_id, status)


@router.get(
    _M,
    response_model=ManifestOut,
    responses=error_responses(401, 403, 404),
    summary="Ver romaneio",
    description="Pedidos e volumes lidos. Exige `pedidos.expedir`.",
)
async def ver_romaneio(manifest_id: UUID, ctx: Expedir, db: DbDep) -> ManifestOut:
    try:
        return await dispatch.get_manifest(db, ctx.tenant_id, manifest_id)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_M}/scans",
    response_model=ManifestOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Ler volume no romaneio",
    description=(
        "Coloca o volume (e o pedido) no romaneio aberto. Ler de novo não muda nada. Recusa "
        "`volume_nao_encontrado`, `pedido_de_retirada`, `pedido_nao_embalado` e "
        "`volume_em_outro_romaneio` (409). Exige `pedidos.expedir`."
    ),
)
async def ler_volume(
    manifest_id: UUID, body: ManifestScanIn, ctx: Expedir, db: DbDep
) -> ManifestOut:
    try:
        return await dispatch.scan_package(db, ctx.tenant_id, ctx.actor, manifest_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.delete(
    f"{_M}/orders/{{order_id}}",
    response_model=ManifestOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Tirar pedido do romaneio",
    description="Só com o romaneio aberto. Exige `pedidos.expedir`.",
)
async def tirar_pedido(manifest_id: UUID, order_id: UUID, ctx: Expedir, db: DbDep) -> ManifestOut:
    try:
        return await dispatch.remove_order(db, ctx.tenant_id, manifest_id, order_id)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_M}/dispatch",
    response_model=ManifestOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Confirmar a saída",
    description=(
        "Exige todos os volumes de cada pedido lidos (`volumes_faltando`) e ao menos um pedido "
        "(`romaneio_vazio`). Os pedidos vão para `despachado`. Exige `pedidos.expedir`."
    ),
)
async def despachar(manifest_id: UUID, body: DispatchIn, ctx: Expedir, db: DbDep) -> ManifestOut:
    try:
        return await dispatch.dispatch(db, ctx.tenant_id, ctx.actor, manifest_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


@router.post(
    f"{_M}/cancel",
    response_model=ManifestOut,
    dependencies=_CSRF,
    responses=_ACAO,
    summary="Cancelar romaneio",
    description="Só aberto. Os volumes ficam livres para outro romaneio. Exige `pedidos.expedir`.",
)
async def cancelar_romaneio(
    manifest_id: UUID, body: CancelManifestIn, ctx: Expedir, db: DbDep
) -> ManifestOut:
    try:
        return await dispatch.cancel_manifest(db, ctx.tenant_id, ctx.actor, manifest_id, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None


# ---------- retirada (ADR-0031 §3) ----------


@router.post(
    "/fulfillment/pickups",
    response_model=TaskOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 422),
    summary="Entregar pelo código de retirada",
    description=(
        "Acha o pedido de retirada embalado pelo código e entrega: pedido `entregue`, tarefa "
        "`retirado`. Código inexistente ou usado: 404 `codigo_nao_encontrado` (fica na "
        "auditoria). Exige `pedidos.expedir`."
    ),
)
async def retirar(body: PickupIn, ctx: Expedir, db: DbDep) -> TaskOut:
    try:
        return await dispatch.pick_up(db, ctx.tenant_id, ctx.actor, body)
    except service.FulfillmentError as e:
        raise _erro(e) from None
