"""Efeito do pedido na expedição, na MESMA transação do pedido (ADR-0030 §1 e §7).

Separado do serviço da expedição para o serviço de pedidos poder chamar sem dependência
circular (mesmo padrão de `payments/ledger.py`). Nada aqui faz commit.
"""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.db import utcnow
from sysordem_api.fulfillment.models import FulfillmentItem, FulfillmentTask
from sysordem_api.orders.models import Order, OrderItem

OPEN = frozenset({"a_separar", "separando", "com_falta", "a_conferir", "conferindo"})
ZERO = Decimal(0)


async def task_of(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, *, lock: bool = False
) -> FulfillmentTask | None:
    q = select(FulfillmentTask).where(
        FulfillmentTask.tenant_id == tenant_id, FulfillmentTask.order_id == order_id
    )
    if lock:
        q = q.with_for_update()
    return await db.scalar(q.execution_options(populate_existing=True))


async def order_confirmed(db: AsyncSession, order: Order) -> FulfillmentTask:
    """Cria a tarefa do pedido confirmado. Já existe: devolve a mesma (idempotente)."""
    found = await task_of(db, order.tenant_id, order.id)
    if found is not None:
        return found
    now = utcnow()
    task = FulfillmentTask(
        id=uuid.uuid4(),
        tenant_id=order.tenant_id,
        order_id=order.id,
        status="a_separar",
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    await db.flush()
    lines = (
        await db.scalars(
            select(OrderItem)
            .where(OrderItem.tenant_id == order.tenant_id, OrderItem.order_id == order.id)
            .order_by(OrderItem.position)
        )
    ).all()
    for line in lines:
        db.add(
            FulfillmentItem(
                id=uuid.uuid4(),
                tenant_id=order.tenant_id,
                task_id=task.id,
                order_item_id=line.id,
                variant_id=line.variant_id,
                position=line.position,
                quantity=line.quantity,
                picked=ZERO,
                checked=ZERO,
                short=ZERO,
            )
        )
    await db.flush()
    return task


async def has_open_task(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> bool:
    task = await task_of(db, tenant_id, order_id)
    return task is not None and task.status in OPEN


async def close_without_packing(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID
) -> FulfillmentTask | None:
    """Pedido cancelado ou entregue sem expedição: a tarefa aberta é cancelada."""
    task = await task_of(db, tenant_id, order_id, lock=True)
    if task is None or task.status not in OPEN:
        return None
    now = utcnow()
    task.status = "cancelado"
    task.cancelled_at = now
    task.updated_at = now
    await db.flush()
    return task
