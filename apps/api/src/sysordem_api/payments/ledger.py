"""Efeito do cancelamento do pedido nas cobranças, na MESMA transação (ADR-0023 §5 e §6).

Fica separado do serviço de pagamentos para o serviço de pedidos poder chamar sem importar
o provedor. Pedir a devolução ao provedor acontece depois do commit (`service.push_refunds`).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.db import utcnow
from sysordem_api.payments.models import Payment


def audit_change(
    db: AsyncSession, p: Payment, actor: Actor, before: str, reason: str | None = None
) -> None:
    record(
        db,
        tenant_id=p.tenant_id,
        actor=actor,
        action=AuditAction.PAGAMENTO_ATUALIZADO,
        entity_type="pagamento",
        entity_id=p.id,
        changes={"pedido": str(p.order_id), "de": before, "para": p.status},
        reason=reason,
    )


def set_status(
    db: AsyncSession, p: Payment, to: str, actor: Actor, reason: str | None = None
) -> None:
    if p.status == to:
        return
    before = p.status
    now = utcnow()
    p.status = to
    if to == "aprovado" and p.paid_at is None:
        p.paid_at = now
    if to == "estornado":
        p.paid_at = p.paid_at or now
        p.refunded_at = now
    p.updated_at = now
    audit_change(db, p, actor, before, reason)


async def order_cancelled(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    order_id: uuid.UUID,
    *,
    expired: bool,
    actor: Actor,
) -> None:
    """Pix pendente deixa de valer; Pix pago passa a esperar devolução."""
    rows = (
        await db.scalars(
            select(Payment).where(
                Payment.tenant_id == tenant_id,
                Payment.order_id == order_id,
                Payment.status.in_(("pendente", "aprovado")),
            )
        )
    ).all()
    for p in rows:
        if p.status == "pendente":
            set_status(db, p, "expirado" if expired else "cancelado", actor)
        else:
            set_status(db, p, "estorno_solicitado", actor, "Pedido cancelado")
