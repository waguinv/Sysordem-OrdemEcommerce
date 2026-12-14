"""Regras do PDV (ADR-0035).

- Um caixa aberto por empresa; abrir, vender, lançar e fechar travam o caixa (`FOR UPDATE`).
- A venda reaproveita o pedido (preço, desconto, custo, estoque) numa transação só: cria,
  fecha, confirma, entrega e lança as formas de pagamento no caixa.
- Movimentos só se acrescentam; cancelar a venda lança estorno.
- Esperado, diferença e totais só para quem tem `caixa.conferir` (fechamento cego).

Toda escrita faz commit aqui; erro antes do commit não grava nada.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.catalog.listing import decode_cursor, encode_cursor
from sysordem_api.db import utcnow
from sysordem_api.orders import service as orders
from sysordem_api.orders.models import Order
from sysordem_api.orders.schemas import OrderCreate
from sysordem_api.pos.models import CashMovement, CashSession, PosSale
from sysordem_api.pos.schemas import (
    MethodTotalOut,
    MovementIn,
    MovementOut,
    PosCancelIn,
    PosPaymentIn,
    PosPaymentOut,
    PosSaleIn,
    PosSaleOut,
    SessionCloseIn,
    SessionDetailOut,
    SessionOpenIn,
    SessionOut,
    SessionPage,
    SessionSummary,
)
from sysordem_api.tenants.permissions import Permission

ZERO = Decimal("0.00")
CASH = "dinheiro"
METHODS = ("dinheiro", "pix", "cartao_debito", "cartao_credito", "outro")
KEY_PREFIX = "pdv:"  # a venda usa a chave de idempotência do pedido com este prefixo


class PosError(Exception):
    """Regra violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


def _constraint(e: IntegrityError) -> str | None:
    return getattr(getattr(e.orig, "diag", None), "constraint_name", None)


def _hash(body: BaseModel) -> str:
    raw = json.dumps(body.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


# ---------- pagamentos (puro) ----------


@dataclass(frozen=True)
class Line:
    method: str
    amount: Decimal  # o que ficou na forma (dinheiro: sem o troco)
    received: Decimal | None
    change: Decimal | None
    installments: int | None
    nsu: str | None
    authorization: str | None
    note: str | None


def settle(total: Decimal, payments: list[PosPaymentIn]) -> tuple[list[Line], Decimal]:
    """Confere os pagamentos contra o total do backend e calcula o troco.

    As formas sem dinheiro não passam do total; o dinheiro cobre o que falta e o excesso dele
    vira troco. Dinheiro informado quando nada falta é recusado (seria só troco).
    """
    noncash = sum((p.amount for p in payments if p.method != CASH), ZERO)
    cash = next((p for p in payments if p.method == CASH), None)
    if noncash > total:
        raise PosError("pagamento_maior_que_o_total", {"total": str(total)})
    remaining = total - noncash
    change = ZERO
    if cash is None:
        if remaining > ZERO:
            raise PosError("pagamento_incompleto", {"total": str(total), "missing": str(remaining)})
    else:
        if remaining == ZERO:
            raise PosError("pagamento_maior_que_o_total", {"total": str(total)})
        if cash.amount < remaining:
            missing = remaining - cash.amount
            raise PosError("pagamento_incompleto", {"total": str(total), "missing": str(missing)})
        change = cash.amount - remaining
    lines = [
        Line(
            method=p.method,
            amount=remaining if p.method == CASH else p.amount,
            received=p.amount if p.method == CASH else None,
            change=change if p.method == CASH else None,
            installments=p.installments,
            nsu=p.nsu,
            authorization=p.authorization,
            note=p.note,
        )
        for p in payments
    ]
    return lines, change


def order_payment_method(lines: list[Line]) -> str:
    if not lines:
        return "outro"  # total zero
    return lines[0].method if len(lines) == 1 else "misto"


# ---------- leitura ----------


async def _open(db: AsyncSession, tenant_id: uuid.UUID, *, lock: bool) -> CashSession | None:
    stmt = select(CashSession).where(
        CashSession.tenant_id == tenant_id, CashSession.status == "aberto"
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(stmt)


async def _lock_open(db: AsyncSession, tenant_id: uuid.UUID) -> CashSession:
    session = await _open(db, tenant_id, lock=True)
    if session is None:
        raise PosError("caixa_fechado")
    return session


async def _sums(db: AsyncSession, session: CashSession) -> dict[tuple[str, str], Decimal]:
    rows = await db.execute(
        select(CashMovement.kind, CashMovement.method, func.sum(CashMovement.amount))
        .where(
            CashMovement.tenant_id == session.tenant_id,
            CashMovement.session_id == session.id,
        )
        .group_by(CashMovement.kind, CashMovement.method)
    )
    return {(k, m): Decimal(v) for k, m, v in rows.all()}


def expected_cash(opening: Decimal, sums: dict[tuple[str, str], Decimal]) -> Decimal:
    """Troco inicial + vendas em dinheiro (sem o troco) - estornos em dinheiro + suprimentos
    - sangrias."""
    get = sums.get
    return (
        opening
        + get(("venda", CASH), ZERO)
        - get(("estorno", CASH), ZERO)
        + get(("suprimento", CASH), ZERO)
        - get(("sangria", CASH), ZERO)
    )


async def _sale_count(db: AsyncSession, session: CashSession) -> int:
    n = await db.scalar(
        select(func.count())
        .select_from(PosSale)
        .where(
            PosSale.tenant_id == session.tenant_id,
            PosSale.session_id == session.id,
            PosSale.cancelled_at.is_(None),
        )
    )
    return int(n or 0)


async def _session_fields(db: AsyncSession, session: CashSession, conferir: bool) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": session.id,
        "number": session.number,
        "status": session.status,
        "opening_amount": session.opening_amount,
        "opened_by": session.opened_by,
        "opened_at": session.opened_at,
        "sale_count": await _sale_count(db, session),
        "closed_by": session.closed_by,
        "closed_at": session.closed_at,
        "counted_cash": session.counted_cash,
        "close_note": session.close_note,
        "expected_cash": None,
        "difference": None,
        "totals": None,
        "supplies": None,
        "withdrawals": None,
    }
    if not conferir:
        return fields
    sums = await _sums(db, session)
    expected = (
        session.expected_cash
        if session.expected_cash is not None
        else expected_cash(session.opening_amount, sums)
    )
    totals = []
    for m in METHODS:
        sales, reversals = sums.get(("venda", m), ZERO), sums.get(("estorno", m), ZERO)
        if sales or reversals:
            totals.append(
                MethodTotalOut(method=m, sales=sales, reversals=reversals, net=sales - reversals)  # type: ignore[arg-type]
            )
    fields |= {
        "expected_cash": expected,
        "difference": (
            session.counted_cash - expected if session.counted_cash is not None else None
        ),
        "totals": totals,
        "supplies": sums.get(("suprimento", CASH), ZERO),
        "withdrawals": sums.get(("sangria", CASH), ZERO),
    }
    return fields


async def _session_out(db: AsyncSession, session: CashSession, conferir: bool) -> SessionOut:
    return SessionOut(**await _session_fields(db, session, conferir))


def _movement_out(m: CashMovement, number: int | None) -> MovementOut:
    return MovementOut(
        id=m.id,
        kind=m.kind,  # type: ignore[arg-type]
        method=m.method,  # type: ignore[arg-type]
        amount=m.amount,
        order_id=m.order_id,
        order_number=number,
        reason=m.reason,
        created_by=m.created_by,
        created_at=m.created_at,
    )


async def current_session(
    db: AsyncSession, tenant_id: uuid.UUID, *, conferir: bool
) -> SessionOut | None:
    session = await _open(db, tenant_id, lock=False)
    return None if session is None else await _session_out(db, session, conferir)


async def list_sessions(
    db: AsyncSession, tenant_id: uuid.UUID, cursor: str | None, limit: int
) -> SessionPage:
    stmt = select(CashSession).where(CashSession.tenant_id == tenant_id)
    if cursor is not None:
        values = decode_cursor(cursor, 1)
        if values is None or not isinstance(values[0], int):
            raise PosError("cursor_invalido")
        stmt = stmt.where(CashSession.number < values[0])
    rows = (await db.scalars(stmt.order_by(CashSession.number.desc()).limit(limit + 1))).all()
    page = rows[:limit]
    items = []
    for s in page:
        diff = (
            s.counted_cash - s.expected_cash
            if s.counted_cash is not None and s.expected_cash is not None
            else None
        )
        items.append(
            SessionSummary(
                id=s.id,
                number=s.number,
                status=s.status,  # type: ignore[arg-type]
                opened_at=s.opened_at,
                closed_at=s.closed_at,
                sale_count=await _sale_count(db, s),
                difference=diff,
            )
        )
    next_cursor = encode_cursor([page[-1].number]) if len(rows) > limit else None
    return SessionPage(items=items, next_cursor=next_cursor)


async def get_session(
    db: AsyncSession, tenant_id: uuid.UUID, session_id: uuid.UUID
) -> SessionDetailOut:
    session = await db.scalar(
        select(CashSession).where(CashSession.tenant_id == tenant_id, CashSession.id == session_id)
    )
    if session is None:
        raise PosError("caixa_nao_encontrado")
    rows = await db.execute(
        select(CashMovement, Order.number)
        .outerjoin(
            Order, (Order.tenant_id == CashMovement.tenant_id) & (Order.id == CashMovement.order_id)
        )
        .where(CashMovement.tenant_id == tenant_id, CashMovement.session_id == session.id)
        .order_by(CashMovement.seq)
    )
    movements = [_movement_out(m, n) for m, n in rows.all()]
    return SessionDetailOut(**await _session_fields(db, session, True), movements=movements)


# ---------- caixa ----------


async def open_session(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: SessionOpenIn, *, conferir: bool
) -> SessionOut:
    if await _open(db, tenant_id, lock=False) is not None:
        raise PosError("caixa_ja_aberto")
    last = await db.scalar(
        select(func.max(CashSession.number)).where(CashSession.tenant_id == tenant_id)
    )
    session = CashSession(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        number=(last or 0) + 1,
        status="aberto",
        opening_amount=body.opening_amount,
        opened_by=actor.user_id,
        opened_at=utcnow(),
    )
    db.add(session)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.CAIXA_ABERTO,
        entity_type="caixa",
        entity_id=session.id,
        changes={"numero": session.number, "troco_inicial": str(body.opening_amount)},
    )
    try:
        await db.commit()
    except IntegrityError as e:
        # Dois abrindo ao mesmo tempo: o segundo esbarra no índice de caixa aberto (ou no
        # número) e recebe o mesmo erro de quem chegou depois.
        await db.rollback()
        if _constraint(e) in ("uq_cash_sessions_aberto", "uq_cash_sessions_number"):
            raise PosError("caixa_ja_aberto") from None
        raise
    return await _session_out(db, session, conferir)


async def add_movement(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: MovementIn, key: str
) -> tuple[MovementOut, bool]:
    """Sangria ou suprimento. Devolve o movimento e se foi lançado agora."""
    body_hash = _hash(body)

    async def replay() -> CashMovement | None:
        found = await db.scalar(
            select(CashMovement).where(
                CashMovement.tenant_id == tenant_id, CashMovement.idempotency_key == key
            )
        )
        if found is not None and found.request_hash != body_hash:
            raise PosError("chave_idempotencia_reutilizada")
        return found

    existing = await replay()
    if existing is not None:
        return _movement_out(existing, None), False
    session = await _lock_open(db, tenant_id)
    if body.kind == "sangria":
        available = expected_cash(session.opening_amount, await _sums(db, session))
        if body.amount > available:
            # Sem o valor nos detalhes: a equipe fecha o caixa às cegas.
            raise PosError("sangria_maior_que_o_caixa")
    movement = CashMovement(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        session_id=session.id,
        kind=body.kind,
        method=CASH,
        amount=body.amount,
        reason=body.reason,
        idempotency_key=key,
        request_hash=body_hash,
        created_by=actor.user_id,
        created_at=utcnow(),
    )
    db.add(movement)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.CAIXA_MOVIMENTO,
        entity_type="caixa",
        entity_id=session.id,
        changes={"numero": session.number, "tipo": body.kind, "valor": str(body.amount)},
        reason=body.reason,
    )
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) != "uq_cash_movements_idempotencia":
            raise
        existing = await replay()
        if existing is None:
            raise
        return _movement_out(existing, None), False
    return _movement_out(movement, None), True


async def close_session(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: SessionCloseIn, *, conferir: bool
) -> SessionOut:
    session = await db.scalar(
        select(CashSession)
        .where(CashSession.tenant_id == tenant_id, CashSession.id == body.session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if session is None:
        raise PosError("caixa_nao_encontrado")
    if session.status == "aberto":
        expected = expected_cash(session.opening_amount, await _sums(db, session))
        session.status = "fechado"
        session.closed_by = actor.user_id
        session.closed_at = utcnow()
        session.counted_cash = body.counted_cash
        session.expected_cash = expected
        session.close_note = body.note
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.CAIXA_FECHADO,
            entity_type="caixa",
            entity_id=session.id,
            changes={
                "numero": session.number,
                "contado": str(body.counted_cash),
                "esperado": str(expected),
                "diferenca": str(body.counted_cash - expected),
            },
            reason=body.note,
        )
        await db.commit()
    return await _session_out(db, session, conferir)


# ---------- venda ----------


async def _sale_out(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, show_document: bool
) -> PosSaleOut:
    sale = await db.scalar(
        select(PosSale).where(PosSale.tenant_id == tenant_id, PosSale.order_id == order_id)
    )
    if sale is None:
        raise PosError("venda_nao_encontrada")
    order = await db.scalar(select(Order).where(Order.tenant_id == tenant_id, Order.id == order_id))
    session = await db.scalar(
        select(CashSession).where(
            CashSession.tenant_id == tenant_id, CashSession.id == sale.session_id
        )
    )
    if order is None or session is None:  # impossível: chaves estrangeiras
        raise PosError("venda_nao_encontrada")
    movements = (
        await db.scalars(
            select(CashMovement)
            .where(
                CashMovement.tenant_id == tenant_id,
                CashMovement.order_id == order_id,
                CashMovement.kind == "venda",
            )
            .order_by(CashMovement.seq)
        )
    ).all()
    payments = [
        PosPaymentOut(
            method=m.method,  # type: ignore[arg-type]
            amount=m.amount,
            received=m.received,
            change=m.change_amount,
            installments=m.installments,
            nsu=m.nsu,
            authorization=m.authorization_code,
            note=m.note,
        )
        for m in movements
    ]
    return PosSaleOut(
        order=await orders.order_out(db, order, show_document),
        session_id=session.id,
        session_number=session.number,
        payments=payments,
        change=sale.change_amount,
        cancelled=sale.cancelled_at is not None,
    )


async def get_sale(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, *, show_document: bool
) -> PosSaleOut:
    return await _sale_out(db, tenant_id, order_id, show_document)


async def sell(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    permissions: frozenset[Permission],
    body: PosSaleIn,
    key: str,
) -> tuple[PosSaleOut, bool]:
    """Venda rápida. Devolve a venda e se foi feita agora (`False` = reenvio da chave)."""
    show = Permission.CLIENTES_DOCUMENTO in permissions
    order_key, body_hash = KEY_PREFIX + key, _hash(body)
    existing = await orders.replay(db, tenant_id, order_key, body_hash)
    if existing is not None:
        return await _sale_out(db, tenant_id, existing.id, show), False

    session = await _lock_open(db, tenant_id)
    create = OrderCreate(
        channel="balcao",
        customer_id=body.customer_id,
        items=body.items,
        discount=body.discount,
        notes=body.notes,
        close=True,
    )
    try:
        order = await orders.build_order(
            db, tenant_id, actor, permissions, create, order_key, body_hash
        )
        lines, change = settle(order.total or ZERO, body.payments)  # fechado: total travado
        await orders.confirm_locked(db, order, actor, order_payment_method(lines), None)
        await orders.advance_locked(db, order, "entregue", actor)
        now = utcnow()
        db.add(
            PosSale(
                tenant_id=tenant_id,
                order_id=order.id,
                session_id=session.id,
                change_amount=change,
                created_at=now,
            )
        )
        await db.flush()  # a venda antes dos movimentos (FK sem relationship)
        for line in lines:
            db.add(
                CashMovement(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    session_id=session.id,
                    kind="venda",
                    method=line.method,
                    amount=line.amount,
                    received=line.received,
                    change_amount=line.change,
                    installments=line.installments,
                    nsu=line.nsu,
                    authorization_code=line.authorization,
                    note=line.note,
                    order_id=order.id,
                    created_by=actor.user_id,
                    created_at=now,
                )
            )
        await db.commit()
    except IntegrityError as e:
        # Mesma chave enviada duas vezes ao mesmo tempo: devolve a venda do primeiro.
        await db.rollback()
        if not orders.is_idempotency_race(e):
            raise
        existing = await orders.replay(db, tenant_id, order_key, body_hash)
        if existing is None:
            raise
        return await _sale_out(db, tenant_id, existing.id, show), False
    return await _sale_out(db, tenant_id, order.id, show), True


async def cancel_sale(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    body: PosCancelIn,
    *,
    show_document: bool,
) -> PosSaleOut:
    found = await db.scalar(
        select(PosSale).where(PosSale.tenant_id == tenant_id, PosSale.order_id == order_id)
    )
    if found is None:
        raise PosError("venda_nao_encontrada")
    # Mesma ordem de travas da venda: primeiro o caixa, depois o resto.
    session = await db.scalar(
        select(CashSession)
        .where(CashSession.tenant_id == tenant_id, CashSession.id == found.session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    sale = await db.scalar(
        select(PosSale)
        .where(PosSale.tenant_id == tenant_id, PosSale.order_id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if session is None or sale is None:  # impossível: chaves estrangeiras
        raise PosError("venda_nao_encontrada")
    if sale.cancelled_at is None:
        if session.status != "aberto":
            raise PosError("caixa_da_venda_fechado")
        order = await orders.lock_fresh(db, tenant_id, order_id)
        await orders.cancel_pos_sale_locked(db, order, actor, body.reason)
        now = utcnow()
        sold = (
            await db.scalars(
                select(CashMovement).where(
                    CashMovement.tenant_id == tenant_id,
                    CashMovement.order_id == order_id,
                    CashMovement.kind == "venda",
                )
            )
        ).all()
        for m in sold:
            db.add(
                CashMovement(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    session_id=session.id,
                    kind="estorno",
                    method=m.method,
                    amount=m.amount,
                    order_id=order_id,
                    reason=body.reason,
                    created_by=actor.user_id,
                    created_at=now,
                )
            )
        sale.cancelled_at = now
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.CAIXA_VENDA_CANCELADA,
            entity_type="caixa",
            entity_id=session.id,
            changes={"numero": session.number, "pedido": order.number},
            reason=body.reason,
        )
        await db.commit()
    return await _sale_out(db, tenant_id, order_id, show_document)
