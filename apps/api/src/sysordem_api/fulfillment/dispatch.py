"""Expedição, parte B: romaneio de despacho e código de retirada (FUL-001, ADR-0031).

Ordem de trava igual à da parte A: pedidos primeiro (em ordem de id), depois tarefa e romaneio.
"""

import re
import uuid
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.db import utcnow
from sysordem_api.fulfillment.models import (
    FulfillmentManifest,
    FulfillmentManifestPackage,
    FulfillmentPackage,
    FulfillmentTask,
)
from sysordem_api.fulfillment.schemas import (
    CancelManifestIn,
    DispatchIn,
    ManifestCreate,
    ManifestOrderOut,
    ManifestOut,
    ManifestScanIn,
    ManifestStatus,
    ManifestSummary,
    PickupIn,
    TaskOut,
)
from sysordem_api.fulfillment.service import FulfillmentError, _lock, _out
from sysordem_api.orders import service as orders
from sysordem_api.orders.models import Order

PACKAGE_CODE = re.compile(r"^(\d{1,9})-(\d{1,2})$")
LIST_LIMIT = 100


# ---------- leitura ----------


async def _manifest(
    db: AsyncSession, tenant_id: uuid.UUID, manifest_id: uuid.UUID, *, lock: bool = False
) -> FulfillmentManifest:
    q = select(FulfillmentManifest).where(
        FulfillmentManifest.tenant_id == tenant_id, FulfillmentManifest.id == manifest_id
    )
    if lock:
        q = q.with_for_update()
    found = await db.scalar(q.execution_options(populate_existing=True))
    if found is None:
        raise FulfillmentError("romaneio_nao_encontrado")
    return found


def _summary(m: FulfillmentManifest, orders_count: int, packages_count: int) -> dict[str, Any]:
    return {
        "id": m.id,
        "carrier": m.carrier,
        "status": m.status,
        "orders_count": orders_count,
        "packages_count": packages_count,
        "created_at": m.created_at,
        "dispatched_at": m.dispatched_at,
    }


async def _manifest_out(db: AsyncSession, m: FulfillmentManifest) -> ManifestOut:
    rows = (
        await db.execute(
            select(FulfillmentPackage.number, FulfillmentPackage.total, Order)
            .select_from(FulfillmentManifestPackage)
            .join(
                FulfillmentPackage, FulfillmentPackage.id == FulfillmentManifestPackage.package_id
            )
            .join(Order, Order.id == FulfillmentManifestPackage.order_id)
            .where(FulfillmentManifestPackage.manifest_id == m.id)
            .order_by(Order.number, FulfillmentPackage.number)
        )
    ).all()
    grouped: dict[uuid.UUID, tuple[Order, int, list[int]]] = {}
    for number, total, order in rows:
        grouped.setdefault(order.id, (order, total, []))[2].append(number)
    lines = [
        ManifestOrderOut(
            order_id=o.id,
            order_number=o.number,
            customer_name=o.customer_name,
            packages_total=total,
            packages_scanned=nums,
            complete=len(nums) == total,
        )
        for o, total, nums in grouped.values()
    ]
    return ManifestOut(
        **_summary(m, len(lines), len(rows)),
        note=m.note,
        created_by=m.created_by,
        orders=lines,
        dispatched_by=m.dispatched_by,
        received_by=m.received_by,
        cancelled_at=m.cancelled_at,
        cancel_reason=m.cancel_reason,
    )


async def list_manifests(
    db: AsyncSession, tenant_id: uuid.UUID, status: ManifestStatus | None
) -> list[ManifestSummary]:
    counts = (
        select(
            FulfillmentManifestPackage.manifest_id,
            func.count(func.distinct(FulfillmentManifestPackage.order_id)).label("o"),
            func.count().label("p"),
        )
        .where(FulfillmentManifestPackage.tenant_id == tenant_id)
        .group_by(FulfillmentManifestPackage.manifest_id)
        .subquery()
    )
    q = (
        select(FulfillmentManifest, counts.c.o, counts.c.p)
        .outerjoin(counts, counts.c.manifest_id == FulfillmentManifest.id)
        .where(FulfillmentManifest.tenant_id == tenant_id)
        .order_by(FulfillmentManifest.created_at.desc(), FulfillmentManifest.id)
        .limit(LIST_LIMIT)
    )
    if status:
        q = q.where(FulfillmentManifest.status == status)
    return [ManifestSummary(**_summary(m, o or 0, p or 0)) for m, o, p in (await db.execute(q))]


async def get_manifest(
    db: AsyncSession, tenant_id: uuid.UUID, manifest_id: uuid.UUID
) -> ManifestOut:
    return await _manifest_out(db, await _manifest(db, tenant_id, manifest_id))


# ---------- romaneio ----------


async def create_manifest(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: ManifestCreate
) -> ManifestOut:
    now = utcnow()
    m = FulfillmentManifest(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        carrier=body.carrier.strip(),
        note=body.note,
        status="aberto",
        created_by=actor.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(m)
    await db.commit()
    return await _manifest_out(db, m)


def _require_open(m: FulfillmentManifest) -> None:
    if m.status != "aberto":
        raise FulfillmentError("transicao_invalida", {"status": m.status})


async def scan_package(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    manifest_id: uuid.UUID,
    body: ManifestScanIn,
) -> ManifestOut:
    _require_open(await _manifest(db, tenant_id, manifest_id))
    match = PACKAGE_CODE.match(body.code.strip())
    if match is None:
        raise FulfillmentError("volume_nao_encontrado", {"code": body.code.strip()})
    number, volume = int(match[1]), int(match[2])
    found = (
        await db.execute(
            select(Order.id, FulfillmentPackage.id)
            .join(FulfillmentTask, FulfillmentTask.order_id == Order.id)
            .join(FulfillmentPackage, FulfillmentPackage.task_id == FulfillmentTask.id)
            .where(
                Order.tenant_id == tenant_id,
                Order.number == number,
                FulfillmentPackage.number == volume,
            )
        )
    ).first()
    if found is None:
        raise FulfillmentError("volume_nao_encontrado", {"code": body.code.strip()})
    order_id, package_id = found
    order = await orders.lock_fresh(db, tenant_id, order_id)
    task = await db.scalar(
        select(FulfillmentTask)
        .where(FulfillmentTask.tenant_id == tenant_id, FulfillmentTask.order_id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    m = await _manifest(db, tenant_id, manifest_id, lock=True)
    _require_open(m)
    if order.delivery_method == "retirada":
        raise FulfillmentError("pedido_de_retirada", {"order_number": order.number})
    if task is None or task.status != "embalado" or order.status != "embalado":
        raise FulfillmentError("pedido_nao_embalado", {"status": order.status})
    current = await db.scalar(
        select(FulfillmentManifestPackage.manifest_id).where(
            FulfillmentManifestPackage.package_id == package_id,
            FulfillmentManifestPackage.active.is_(True),
        )
    )
    if current is None:
        db.add(
            FulfillmentManifestPackage(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                manifest_id=m.id,
                package_id=package_id,
                order_id=order_id,
                active=True,
                scanned_by=actor.user_id,
                scanned_at=utcnow(),
            )
        )
        m.updated_at = utcnow()
        await db.commit()
    elif current != m.id:
        raise FulfillmentError("volume_em_outro_romaneio", {"manifest_id": str(current)})
    return await _manifest_out(db, m)


async def remove_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    manifest_id: uuid.UUID,
    order_id: uuid.UUID,
) -> ManifestOut:
    m = await _manifest(db, tenant_id, manifest_id, lock=True)
    _require_open(m)
    await db.execute(
        delete(FulfillmentManifestPackage).where(
            FulfillmentManifestPackage.manifest_id == m.id,
            FulfillmentManifestPackage.order_id == order_id,
        )
    )
    m.updated_at = utcnow()
    await db.commit()
    return await _manifest_out(db, m)


async def _order_ids(db: AsyncSession, manifest_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        (
            await db.scalars(
                select(FulfillmentManifestPackage.order_id).where(
                    FulfillmentManifestPackage.manifest_id == manifest_id
                )
            )
        ).all()
    )


def missing_volumes(lines: list[ManifestOrderOut]) -> list[dict[str, Any]]:
    """Pedidos do romaneio com volume não lido, e quais números faltam."""
    return [
        {
            "order_number": line.order_number,
            "faltando": sorted(set(range(1, line.packages_total + 1)) - set(line.packages_scanned)),
        }
        for line in lines
        if not line.complete
    ]


async def dispatch(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    manifest_id: uuid.UUID,
    body: DispatchIn,
) -> ManifestOut:
    await _manifest(db, tenant_id, manifest_id)  # 404 antes de travar qualquer pedido
    locked: dict[uuid.UUID, Order] = {}
    for oid in sorted(await _order_ids(db, manifest_id)):
        locked[oid] = await orders.lock_fresh(db, tenant_id, oid)
    m = await _manifest(db, tenant_id, manifest_id, lock=True)
    _require_open(m)
    ids = await _order_ids(db, m.id)  # pode ter mudado antes da trava do romaneio
    for oid in sorted(ids - locked.keys()):
        locked[oid] = await orders.lock_fresh(db, tenant_id, oid)
    if not ids:
        raise FulfillmentError("romaneio_vazio")
    out = await _manifest_out(db, m)
    missing = missing_volumes(out.orders)
    if missing:
        raise FulfillmentError("volumes_faltando", missing)
    now = utcnow()
    tasks = (
        await db.scalars(
            select(FulfillmentTask)
            .where(FulfillmentTask.tenant_id == tenant_id, FulfillmentTask.order_id.in_(ids))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    for task in tasks:
        if task.status != "embalado":  # pragma: no cover  (cancelar tira do romaneio)
            raise FulfillmentError("pedido_nao_embalado", {"status": task.status})
        task.status = "despachado"
        task.finished_at = now
        task.finished_by = actor.user_id
        task.updated_at = now
        try:
            await orders.advance_locked(db, locked[task.order_id], "despachado", actor)
        except orders.OrderError as e:
            raise FulfillmentError("pedido_nao_embalado", e.details) from None
    m.status = "despachado"
    m.dispatched_at = now
    m.dispatched_by = actor.user_id
    m.received_by = body.received_by
    m.updated_at = now
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.EXPEDICAO_ROMANEIO_DESPACHADO,
        entity_type="romaneio",
        entity_id=m.id,
        changes={
            "transportador": m.carrier,
            "pedidos": sorted(line.order_number for line in out.orders),
            "volumes": out.packages_count,
        },
    )
    await db.commit()
    return await _manifest_out(db, m)


async def cancel_manifest(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    manifest_id: uuid.UUID,
    body: CancelManifestIn,
) -> ManifestOut:
    m = await _manifest(db, tenant_id, manifest_id, lock=True)
    if m.status == "cancelado":
        return await _manifest_out(db, m)
    _require_open(m)
    await db.execute(
        update(FulfillmentManifestPackage)
        .where(FulfillmentManifestPackage.manifest_id == m.id)
        .values(active=False)
    )
    now = utcnow()
    m.status = "cancelado"
    m.cancelled_at = now
    m.cancelled_by = actor.user_id
    m.cancel_reason = body.reason
    m.updated_at = now
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.EXPEDICAO_ROMANEIO_CANCELADO,
        entity_type="romaneio",
        entity_id=m.id,
        changes={"transportador": m.carrier},
        reason=body.reason,
    )
    await db.commit()
    return await _manifest_out(db, m)


# ---------- retirada ----------


async def pick_up(db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: PickupIn) -> TaskOut:
    code = body.code.strip()
    task_id = await db.scalar(
        select(FulfillmentTask.id).where(
            FulfillmentTask.tenant_id == tenant_id,
            FulfillmentTask.status == "embalado",
            FulfillmentTask.pickup_code == code,
        )
    )
    if task_id is None:
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.EXPEDICAO_RETIRADA_CODIGO_ERRADO,
            entity_type="expedicao",
            entity_id=tenant_id,
            changes={},
        )
        await db.commit()  # a tentativa errada fica na auditoria
        raise FulfillmentError("codigo_nao_encontrado")
    task, order = await _lock(db, tenant_id, task_id)
    if task.status != "embalado" or task.pickup_code != code:  # retirado ao mesmo tempo
        raise FulfillmentError("codigo_nao_encontrado")
    now = utcnow()
    task.status = "retirado"  # antes do avanço: o pedido entregue não cancela esta tarefa
    task.finished_at = now
    task.finished_by = actor.user_id
    task.updated_at = now
    try:
        await orders.advance_locked(db, order, "entregue", actor)
    except orders.OrderError as e:
        raise FulfillmentError("pedido_nao_embalado", e.details) from None
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.EXPEDICAO_RETIRADA,
        entity_type="tarefa_expedicao",
        entity_id=task.id,
        changes={"pedido": str(order.id)},
    )
    await db.commit()
    return await _out(db, task, order)
