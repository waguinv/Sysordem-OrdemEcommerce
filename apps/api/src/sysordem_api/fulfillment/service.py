"""Expedição, parte A: separação, faltas, conferência e volumes (FUL-001, ADR-0030).

Ordem de trava: sempre o pedido primeiro (`orders.lock_fresh`), depois a tarefa. Leitura errada
fica gravada mesmo quando a resposta é erro (commit antes de recusar).
"""

import secrets
import uuid
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.catalog.models import Variant
from sysordem_api.db import utcnow
from sysordem_api.fulfillment.hooks import OPEN, ZERO
from sysordem_api.fulfillment.models import (
    FulfillmentItem,
    FulfillmentManifestPackage,
    FulfillmentPackage,
    FulfillmentScan,
    FulfillmentSettings,
    FulfillmentShortage,
    FulfillmentTask,
)
from sysordem_api.fulfillment.schemas import (
    ConfirmItemIn,
    DecisionIn,
    FulfillmentSettingsOut,
    FulfillmentSettingsUpdate,
    PackageOut,
    PackIn,
    ReturnIn,
    ScanIn,
    ShortageIn,
    ShortageOut,
    Stage,
    StartIn,
    TaskItemOut,
    TaskOut,
    TaskSummary,
)
from sysordem_api.orders import service as orders
from sysordem_api.orders.models import Order, OrderItem
from sysordem_api.stock import service as stock

STAGES: dict[str, tuple[str, ...]] = {
    "separar": ("a_separar", "separando"),
    "conferir": ("a_conferir", "conferindo"),
    "decidir": ("com_falta",),
    "despachar": ("embalado",),
}
QUEUE_LIMIT = 200
REASONS = {"sem_saldo": "sem saldo", "avariado": "avariado", "nao_encontrado": "não encontrado"}


class FulfillmentError(Exception):
    def __init__(self, code: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


# ---------- configuração ----------


async def _scan_required(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    found = await db.get(FulfillmentSettings, tenant_id, populate_existing=True)
    return True if found is None else found.scan_required


async def get_settings(db: AsyncSession, tenant_id: uuid.UUID) -> FulfillmentSettingsOut:
    return FulfillmentSettingsOut(scan_required=await _scan_required(db, tenant_id))


async def update_settings(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: FulfillmentSettingsUpdate
) -> FulfillmentSettingsOut:
    row = await db.get(FulfillmentSettings, tenant_id, with_for_update=True)
    before = True if row is None else row.scan_required
    if row is None:
        row = FulfillmentSettings(tenant_id=tenant_id)
        db.add(row)
    row.scan_required = body.scan_required
    row.updated_at = utcnow()
    row.updated_by = actor.user_id
    if before != body.scan_required:
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.EXPEDICAO_CONFIG_ALTERADA,
            entity_type="expedicao",
            entity_id=tenant_id,
            changes={"leitura_obrigatoria": body.scan_required},
        )
    await db.commit()
    return FulfillmentSettingsOut(scan_required=body.scan_required)


# ---------- leitura (fila e tarefa) ----------


def _summary(task: FulfillmentTask, order: Order, pieces: Decimal) -> dict[str, Any]:
    return {
        "id": task.id,
        "order_id": order.id,
        "order_number": order.number,
        "status": task.status,
        "delivery_method": order.delivery_method,
        "customer_name": order.customer_name,
        "items_count": int(pieces.to_integral_value()),
        "picker_id": task.picker_id,
        "packer_id": task.packer_id,
        "confirmed_at": task.created_at,
    }


async def queue(db: AsyncSession, tenant_id: uuid.UUID, stage: Stage | None) -> list[TaskSummary]:
    statuses = STAGES[stage] if stage else tuple(OPEN)
    pieces = (
        select(FulfillmentItem.task_id, func.sum(FulfillmentItem.quantity).label("q"))
        .where(FulfillmentItem.tenant_id == tenant_id)
        .group_by(FulfillmentItem.task_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(FulfillmentTask, Order, pieces.c.q)
            .join(Order, Order.id == FulfillmentTask.order_id)
            .join(pieces, pieces.c.task_id == FulfillmentTask.id)
            .where(FulfillmentTask.tenant_id == tenant_id, FulfillmentTask.status.in_(statuses))
            .order_by(
                (Order.delivery_method != "retirada").asc(),
                FulfillmentTask.created_at,
                FulfillmentTask.id,
            )
            .limit(QUEUE_LIMIT)
        )
    ).all()
    return [TaskSummary(**_summary(t, o, q)) for t, o, q in rows]


@dataclass
class _Line:
    item: FulfillmentItem
    order_item: OrderItem
    variant: Variant


async def _lines(db: AsyncSession, task: FulfillmentTask) -> list[_Line]:
    rows = (
        await db.execute(
            select(FulfillmentItem, OrderItem, Variant)
            .join(OrderItem, OrderItem.id == FulfillmentItem.order_item_id)
            .join(Variant, Variant.id == FulfillmentItem.variant_id)
            .where(FulfillmentItem.tenant_id == task.tenant_id, FulfillmentItem.task_id == task.id)
            .order_by(FulfillmentItem.position)
            .execution_options(populate_existing=True)
        )
    ).all()
    return [_Line(i, oi, v) for i, oi, v in rows]


async def _out(db: AsyncSession, task: FulfillmentTask, order: Order) -> TaskOut:
    lines = await _lines(db, task)
    shortages = (
        await db.scalars(
            select(FulfillmentShortage)
            .where(FulfillmentShortage.task_id == task.id)
            .order_by(FulfillmentShortage.created_at, FulfillmentShortage.id)
            .execution_options(populate_existing=True)
        )
    ).all()
    packages = (
        await db.scalars(
            select(FulfillmentPackage)
            .where(FulfillmentPackage.task_id == task.id)
            .order_by(FulfillmentPackage.number)
        )
    ).all()
    manifest_id = await db.scalar(
        select(FulfillmentManifestPackage.manifest_id)
        .where(
            FulfillmentManifestPackage.tenant_id == task.tenant_id,
            FulfillmentManifestPackage.order_id == task.order_id,
            FulfillmentManifestPackage.active.is_(True),
        )
        .limit(1)
    )
    wrong = await db.scalar(
        select(func.count())
        .select_from(FulfillmentScan)
        .where(FulfillmentScan.task_id == task.id, FulfillmentScan.ok.is_(False))
    )
    pieces = sum((x.item.quantity for x in lines), ZERO)
    return TaskOut(
        **_summary(task, order, pieces),
        items=[
            TaskItemOut(
                id=x.item.id,
                variant_id=x.item.variant_id,
                sku=x.order_item.sku,
                product_name=x.order_item.product_name,
                options=x.order_item.options,
                barcode=x.variant.barcode,
                internal_code=x.variant.internal_code,
                quantity=x.item.quantity,
                picked=x.item.picked,
                checked=x.item.checked,
                short=x.item.short,
            )
            for x in lines
        ],
        shortages=[
            ShortageOut(
                id=s.id,
                item_id=s.item_id,
                quantity=s.quantity,
                reason=s.reason,  # type: ignore[arg-type]
                note=s.note,
                status=s.status,  # type: ignore[arg-type]
                created_by=s.created_by,
                created_at=s.created_at,
                decided_by=s.decided_by,
                decided_at=s.decided_at,
            )
            for s in shortages
        ],
        packages=[
            PackageOut(
                code=f"{order.number}-{p.number}",
                number=p.number,
                total=p.total,
                weight_grams=p.weight_grams,
                height_cm=p.height_cm,
                width_cm=p.width_cm,
                length_cm=p.length_cm,
            )
            for p in packages
        ],
        wrong_scans=wrong or 0,
        picked_at=task.picked_at,
        packed_at=task.packed_at,
        pickup_code=task.pickup_code if task.status == "embalado" else None,
        manifest_id=manifest_id,
        finished_at=task.finished_at,
        finished_by=task.finished_by,
    )


async def _find(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    task_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
) -> FulfillmentTask:
    q = select(FulfillmentTask).where(FulfillmentTask.tenant_id == tenant_id)
    q = (
        q.where(FulfillmentTask.id == task_id)
        if task_id
        else q.where(FulfillmentTask.order_id == order_id)
    )
    found = await db.scalar(q.execution_options(populate_existing=True))
    if found is None:
        raise FulfillmentError("tarefa_nao_encontrada")
    return found


async def _order(db: AsyncSession, task: FulfillmentTask) -> Order:
    order = await db.get(Order, task.order_id)
    if order is None:  # pragma: no cover  (chave estrangeira garante)
        raise FulfillmentError("tarefa_nao_encontrada")
    return order


async def get_task(db: AsyncSession, tenant_id: uuid.UUID, task_id: uuid.UUID) -> TaskOut:
    task = await _find(db, tenant_id, task_id=task_id)
    return await _out(db, task, await _order(db, task))


async def task_for_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> TaskOut:
    task = await _find(db, tenant_id, order_id=order_id)
    return await _out(db, task, await _order(db, task))


# ---------- ações ----------


async def _lock(
    db: AsyncSession, tenant_id: uuid.UUID, task_id: uuid.UUID
) -> tuple[FulfillmentTask, Order]:
    """Pedido primeiro, depois a tarefa (mesma ordem de trava do resto do sistema)."""
    task = await _find(db, tenant_id, task_id=task_id)
    order = await orders.lock_fresh(db, tenant_id, task.order_id)
    locked = await db.scalar(
        select(FulfillmentTask)
        .where(FulfillmentTask.id == task.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if locked is None:  # pragma: no cover  (a tarefa não se apaga)
        raise FulfillmentError("tarefa_nao_encontrada")
    return locked, order


def _require(task: FulfillmentTask, *statuses: str) -> None:
    if task.status not in statuses:
        raise FulfillmentError("transicao_invalida", {"status": task.status})


def _owner(task: FulfillmentTask, actor: Actor) -> None:
    holder = task.picker_id if task.status == "separando" else task.packer_id
    if holder != actor.user_id:
        raise FulfillmentError("tarefa_com_outra_pessoa")


def _audit(
    db: AsyncSession,
    task: FulfillmentTask,
    actor: Actor,
    action: AuditAction,
    changes: dict[str, Any],
    reason: str | None = None,
) -> None:
    record(
        db,
        tenant_id=task.tenant_id,
        actor=actor,
        action=action,
        entity_type="tarefa_expedicao",
        entity_id=task.id,
        changes={"pedido": str(task.order_id), **changes},
        reason=reason,
    )


async def _start(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    task_id: uuid.UUID,
    body: StartIn,
    *,
    waiting: str,
    working: str,
    holder_attr: str,
) -> TaskOut:
    task, order = await _lock(db, tenant_id, task_id)
    holder = getattr(task, holder_attr)
    if task.status == working and holder == actor.user_id:
        return await _out(db, task, order)
    if task.status == working:
        if not body.take_over:
            raise FulfillmentError("tarefa_com_outra_pessoa")
        _audit(
            db,
            task,
            actor,
            AuditAction.EXPEDICAO_ASSUMIDA,
            {"etapa": working, "de": str(holder) if holder else None},
        )
    else:
        _require(task, waiting)
    setattr(task, holder_attr, actor.user_id)
    task.status = working
    task.updated_at = utcnow()
    if working == "separando" and order.status == "confirmado":
        await orders.advance_locked(db, order, "em_separacao", actor)
    await db.commit()
    return await _out(db, task, order)


async def start_picking(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID, body: StartIn
) -> TaskOut:
    return await _start(
        db,
        tenant_id,
        actor,
        task_id,
        body,
        waiting="a_separar",
        working="separando",
        holder_attr="picker_id",
    )


async def start_checking(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID, body: StartIn
) -> TaskOut:
    return await _start(
        db,
        tenant_id,
        actor,
        task_id,
        body,
        waiting="a_conferir",
        working="conferindo",
        holder_attr="packer_id",
    )


def _remaining(item: FulfillmentItem, picking: bool) -> Decimal:
    return item.quantity - item.picked - item.short if picking else item.picked - item.checked


def _match(lines: list[_Line], code: str, picking: bool) -> _Line | None:
    """EAN, código interno ou SKU (sem diferenciar maiúsculas). Se o código aparece em mais de
    uma linha, a primeira que ainda falta."""
    wanted = code.strip().upper()
    if not wanted:
        return None
    found = [
        x
        for x in lines
        if wanted in {x.variant.barcode, x.variant.internal_code, x.variant.sku.upper()}
    ]
    for x in found:
        if _remaining(x.item, picking) > 0:
            return x
    return found[0] if found else None


async def _count(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    task_id: uuid.UUID,
    quantity: Decimal,
    *,
    code: str | None = None,
    item_id: uuid.UUID | None = None,
) -> TaskOut:
    task, order = await _lock(db, tenant_id, task_id)
    _require(task, "separando", "conferindo")
    _owner(task, actor)
    picking = task.status == "separando"
    manual = code is None
    if manual and await _scan_required(db, tenant_id):
        raise FulfillmentError("leitura_obrigatoria")
    lines = await _lines(db, task)
    line = (
        next((x for x in lines if x.item.id == item_id), None)
        if manual
        else _match(lines, code or "", picking)
    )
    if manual and line is None:
        raise FulfillmentError("item_nao_encontrado")
    scan = FulfillmentScan(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        task_id=task.id,
        stage="separacao" if picking else "conferencia",
        code=code.strip()[:40] if code else None,
        item_id=line.item.id if line else None,
        quantity=quantity,
        ok=False,
        manual=manual,
        user_id=actor.user_id,
        created_at=utcnow(),
    )
    db.add(scan)
    if line is None:
        await db.commit()  # a leitura errada fica gravada
        raise FulfillmentError("item_errado", {"code": scan.code})
    left = _remaining(line.item, picking)
    if quantity > left:
        await db.commit()
        raise FulfillmentError(
            "quantidade_excedida", {"item_id": str(line.item.id), "restante": str(left)}
        )
    if picking:
        line.item.picked += quantity
    else:
        line.item.checked += quantity
    scan.ok = True
    task.updated_at = utcnow()
    await db.commit()
    return await _out(db, task, order)


async def scan(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID, body: ScanIn
) -> TaskOut:
    return await _count(db, tenant_id, actor, task_id, body.quantity, code=body.code)


async def confirm_item(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    task_id: uuid.UUID,
    item_id: uuid.UUID,
    body: ConfirmItemIn,
) -> TaskOut:
    return await _count(db, tenant_id, actor, task_id, body.quantity, item_id=item_id)


async def add_shortage(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID, body: ShortageIn
) -> TaskOut:
    task, order = await _lock(db, tenant_id, task_id)
    _require(task, "separando")
    _owner(task, actor)
    line = next((x for x in await _lines(db, task) if x.item.id == body.item_id), None)
    if line is None:
        raise FulfillmentError("item_nao_encontrado")
    left = _remaining(line.item, True)
    if body.quantity > left:
        raise FulfillmentError(
            "quantidade_excedida", {"item_id": str(line.item.id), "restante": str(left)}
        )
    now = utcnow()
    line.item.short += body.quantity
    shortage = FulfillmentShortage(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        task_id=task.id,
        item_id=line.item.id,
        quantity=body.quantity,
        reason=body.reason,
        note=body.note,
        status="aberta",
        created_by=actor.user_id,
        created_at=now,
    )
    db.add(shortage)
    task.updated_at = now
    _audit(
        db,
        task,
        actor,
        AuditAction.EXPEDICAO_FALTA,
        {"sku": line.order_item.sku, "quantidade": str(body.quantity), "motivo": body.reason},
        body.note,
    )
    await db.commit()
    return await _out(db, task, order)


async def finish_picking(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID
) -> TaskOut:
    task, order = await _lock(db, tenant_id, task_id)
    _require(task, "separando")
    _owner(task, actor)
    items = [x.item for x in await _lines(db, task)]
    missing = [str(i.id) for i in items if i.picked + i.short != i.quantity]
    if missing:
        raise FulfillmentError("separacao_incompleta", {"itens": missing})
    now = utcnow()
    task.status = "com_falta" if any(i.short > 0 for i in items) else "a_conferir"
    task.picked_at = now
    task.updated_at = now
    await db.commit()
    return await _out(db, task, order)


async def decide(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID, body: DecisionIn
) -> TaskOut:
    task, order = await _lock(db, tenant_id, task_id)
    _require(task, "com_falta")
    now = utcnow()
    lines = await _lines(db, task)
    by_item = {x.item.id: x for x in lines}
    open_ = (
        await db.scalars(
            select(FulfillmentShortage)
            .where(FulfillmentShortage.task_id == task.id, FulfillmentShortage.status == "aberta")
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    if body.decision == "aguardar_reposicao":
        for s in open_:
            s.status, s.decided_by, s.decided_at = "aguardando_reposicao", actor.user_id, now
        for x in lines:
            x.item.short = ZERO
        task.status = "a_separar"
        task.picker_id = None
        task.updated_at = now
    else:
        if order.reservation_id is None:  # pedido confirmado sempre tem reserva
            raise FulfillmentError("transicao_invalida", {"status": order.status})
        try:
            await orders.cancel_locked(db, order, actor, body.reason)
        except orders.OrderError as e:
            raise FulfillmentError(e.code, e.details) from None
        quantities: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
        for s in open_:
            quantities[by_item[s.item_id].item.variant_id] += s.quantity
        motivos = ", ".join(sorted({REASONS[s.reason] for s in open_}))
        movement_id = await stock.write_off_shortage(
            db,
            tenant_id,
            order.reservation_id,
            dict(quantities),
            reason=f"Falta na separação do pedido {order.number} ({motivos})",
            source_id=task.id,
            actor=actor,
        )
        for s in open_:
            s.status, s.decided_by, s.decided_at = "baixada", actor.user_id, now
            s.movement_id = movement_id
    _audit(
        db,
        task,
        actor,
        AuditAction.EXPEDICAO_FALTA_DECIDIDA,
        {"decisao": body.decision, "faltas": len(open_)},
        body.reason,
    )
    await db.commit()
    return await _out(db, task, order)


async def return_to_picking(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID, body: ReturnIn
) -> TaskOut:
    task, order = await _lock(db, tenant_id, task_id)
    _require(task, "a_conferir", "conferindo")
    for x in await _lines(db, task):
        x.item.checked = ZERO
        x.item.picked = ZERO
    task.status = "a_separar"
    task.picker_id = None
    task.packer_id = None
    task.picked_at = None
    task.updated_at = utcnow()
    _audit(db, task, actor, AuditAction.EXPEDICAO_DEVOLVIDA, {}, body.reason)
    await db.commit()
    return await _out(db, task, order)


async def _new_pickup_code(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    """6 dígitos, único entre as retiradas pendentes da empresa (ADR-0031 §3)."""
    for _ in range(20):
        code = f"{secrets.randbelow(10**6):06d}"
        taken = await db.scalar(
            select(FulfillmentTask.id).where(
                FulfillmentTask.tenant_id == tenant_id,
                FulfillmentTask.status == "embalado",
                FulfillmentTask.pickup_code == code,
            )
        )
        if taken is None:
            return code
    raise FulfillmentError("transicao_invalida")  # pragma: no cover  (1 milhão de códigos)


async def pack(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, task_id: uuid.UUID, body: PackIn
) -> TaskOut:
    task, order = await _lock(db, tenant_id, task_id)
    _require(task, "conferindo")
    _owner(task, actor)
    items = [x.item for x in await _lines(db, task)]
    missing = [str(i.id) for i in items if i.checked != i.quantity]
    if missing:
        raise FulfillmentError("conferencia_incompleta", {"itens": missing})
    now = utcnow()
    total = len(body.packages)
    for n, p in enumerate(body.packages, start=1):
        db.add(
            FulfillmentPackage(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                task_id=task.id,
                number=n,
                total=total,
                weight_grams=p.weight_grams,
                height_cm=p.height_cm,
                width_cm=p.width_cm,
                length_cm=p.length_cm,
                created_by=actor.user_id,
                created_at=now,
            )
        )
    task.status = "embalado"
    task.packed_at = now
    if order.delivery_method == "retirada":
        task.pickup_code = await _new_pickup_code(db, tenant_id)
    task.updated_at = now
    try:
        await orders.advance_locked(db, order, "embalado", actor)
    except orders.OrderError as e:
        raise FulfillmentError(e.code, e.details) from None
    _audit(db, task, actor, AuditAction.EXPEDICAO_EMBALADA, {"volumes": total})
    await db.commit()
    return await _out(db, task, order)
