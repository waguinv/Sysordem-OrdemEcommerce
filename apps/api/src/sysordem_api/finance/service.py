"""Regras do financeiro (FIN-001, ADR-0046).

- A conta nasce com as parcelas; o valor da conta é a soma delas e não muda depois.
- Baixa e estorno travam a parcela (`FOR UPDATE`) e só se acrescentam; o estorno devolve a
  parcela a `aberta`. Cada baixa só se estorna uma vez.
- Cancelar a conta exige que nada esteja pago em vigor.
- "Vencida" e "parcial" são calculadas (aberta antes de hoje; aberta com algo pago).

Toda escrita faz commit aqui; erro antes do commit não grava nada.
"""

import hashlib
import json
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.auth.models import User
from sysordem_api.catalog.listing import decode_cursor, encode_cursor, like_pattern
from sysordem_api.db import utcnow
from sysordem_api.finance.models import (
    FinanceCategory,
    FinanceEntry,
    FinanceInstallment,
    FinancePayment,
)
from sysordem_api.finance.schemas import (
    FinCategoryIn,
    FinCategoryOut,
    FinEntryCancelIn,
    FinEntryCreate,
    FinEntryOut,
    FinEntryUpdate,
    FinInstallmentDetailOut,
    FinInstallmentOut,
    FinInstallmentPage,
    FinInstallmentUpdate,
    FinKindSummary,
    FinPaymentIn,
    FinPaymentOut,
    FinReverseIn,
    FinSummaryOut,
    InstallmentFilter,
)
from sysordem_api.parties.models import Customer, Supplier
from sysordem_api.plans.service import today

ZERO = Decimal("0.00")


class FinanceError(Exception):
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


def remaining_of(amount: Decimal, paid: Decimal, status: str) -> Decimal:
    return amount - paid if status == "aberta" else ZERO


def is_overdue(status: str, due: date, day: date) -> bool:
    return status == "aberta" and due < day


def apply_payment(amount: Decimal, paid: Decimal, value: Decimal) -> tuple[Decimal, str]:
    """Nova soma paga e situação depois de uma baixa. Recusa passar do que falta."""
    left = amount - paid
    if value > left:
        raise FinanceError("valor_maior_que_o_saldo", {"remaining": str(left)})
    new_paid = paid + value
    return new_paid, "paga" if new_paid == amount else "aberta"


# ---------- categorias ----------


async def list_categories(db: AsyncSession, tenant_id: uuid.UUID) -> list[FinCategoryOut]:
    rows = await db.scalars(
        select(FinanceCategory)
        .where(FinanceCategory.tenant_id == tenant_id)
        .order_by(FinanceCategory.kind, func.lower(FinanceCategory.name))
    )
    return [FinCategoryOut(id=c.id, kind=c.kind, name=c.name) for c in rows]  # type: ignore[arg-type]


async def create_category(
    db: AsyncSession, tenant_id: uuid.UUID, body: FinCategoryIn
) -> FinCategoryOut:
    cat = FinanceCategory(
        id=uuid.uuid4(), tenant_id=tenant_id, kind=body.kind, name=body.name, created_at=utcnow()
    )
    db.add(cat)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) == "uq_finance_categories_nome":
            raise FinanceError("categoria_ja_existe") from None
        raise
    return FinCategoryOut(id=cat.id, kind=body.kind, name=cat.name)


# ---------- leitura ----------

_Cat = aliased(FinanceCategory)
_Creator = aliased(User)


def _count_subquery() -> Any:
    inner = aliased(FinanceInstallment)
    return (
        select(func.count())
        .where(inner.tenant_id == FinanceInstallment.tenant_id)
        .where(inner.entry_id == FinanceInstallment.entry_id)
        .correlate(FinanceInstallment)
        .scalar_subquery()
    )


def _party_name() -> Any:
    return func.coalesce(Customer.name, func.coalesce(Supplier.trade_name, Supplier.name))


def _installment_query(tenant_id: uuid.UUID) -> Select[Any]:
    return (
        select(
            FinanceInstallment,
            FinanceEntry.kind,
            FinanceEntry.description,
            _Cat.name,
            _party_name(),
            _count_subquery(),
        )
        .join(
            FinanceEntry,
            and_(
                FinanceEntry.tenant_id == FinanceInstallment.tenant_id,
                FinanceEntry.id == FinanceInstallment.entry_id,
            ),
        )
        .outerjoin(
            _Cat,
            and_(_Cat.tenant_id == FinanceEntry.tenant_id, _Cat.id == FinanceEntry.category_id),
        )
        .outerjoin(
            Customer,
            and_(
                Customer.tenant_id == FinanceEntry.tenant_id,
                Customer.id == FinanceEntry.customer_id,
            ),
        )
        .outerjoin(
            Supplier,
            and_(
                Supplier.tenant_id == FinanceEntry.tenant_id,
                Supplier.id == FinanceEntry.supplier_id,
            ),
        )
        .where(FinanceInstallment.tenant_id == tenant_id)
    )


def _installment_out(row: Any, day: date) -> FinInstallmentOut:
    inst: FinanceInstallment = row[0]
    return FinInstallmentOut(
        id=inst.id,
        entry_id=inst.entry_id,
        number=inst.number,
        count=row[5],
        due_date=inst.due_date,
        amount=inst.amount,
        paid_amount=inst.paid_amount,
        remaining=remaining_of(inst.amount, inst.paid_amount, inst.status),
        status=inst.status,  # type: ignore[arg-type]
        overdue=is_overdue(inst.status, inst.due_date, day),
        kind=row[1],
        description=row[2],
        category_name=row[3],
        party_name=row[4],
    )


async def _payments(
    db: AsyncSession, tenant_id: uuid.UUID, installment_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[FinPaymentOut]]:
    if not installment_ids:
        return {}
    rev = aliased(FinancePayment)
    reversed_ = (
        select(rev.id)
        .where(rev.tenant_id == FinancePayment.tenant_id, rev.reverses_id == FinancePayment.id)
        .exists()
    )
    rows = await db.execute(
        select(FinancePayment, reversed_, _Creator.name)
        .outerjoin(_Creator, _Creator.id == FinancePayment.created_by)
        .where(
            FinancePayment.tenant_id == tenant_id,
            FinancePayment.installment_id.in_(installment_ids),
        )
        .order_by(FinancePayment.seq)
    )
    out: dict[uuid.UUID, list[FinPaymentOut]] = {}
    for p, was_reversed, creator in rows:
        out.setdefault(p.installment_id, []).append(
            FinPaymentOut(
                id=p.id,
                kind=p.kind,  # type: ignore[arg-type]
                amount=p.amount,
                paid_on=p.paid_on,
                method=p.method,  # type: ignore[arg-type]
                note=p.note,
                reason=p.reason,
                reverses_id=p.reverses_id,
                reversed=bool(was_reversed) and p.kind == "baixa",
                created_by_name=creator,
                created_at=p.created_at,
            )
        )
    return out


async def get_installment(
    db: AsyncSession, tenant_id: uuid.UUID, installment_id: uuid.UUID
) -> FinInstallmentDetailOut:
    row = (
        await db.execute(
            _installment_query(tenant_id).where(FinanceInstallment.id == installment_id)
        )
    ).first()
    if row is None:
        raise FinanceError("parcela_nao_encontrada")
    base = _installment_out(row, today())
    pays = await _payments(db, tenant_id, [base.id])
    return FinInstallmentDetailOut(**base.model_dump(), payments=pays.get(base.id, []))


async def get_entry(db: AsyncSession, tenant_id: uuid.UUID, entry_id: uuid.UUID) -> FinEntryOut:
    row = (
        await db.execute(
            select(FinanceEntry, _Cat.name, _party_name(), _Creator.name)
            .outerjoin(
                _Cat,
                and_(_Cat.tenant_id == FinanceEntry.tenant_id, _Cat.id == FinanceEntry.category_id),
            )
            .outerjoin(
                Customer,
                and_(
                    Customer.tenant_id == FinanceEntry.tenant_id,
                    Customer.id == FinanceEntry.customer_id,
                ),
            )
            .outerjoin(
                Supplier,
                and_(
                    Supplier.tenant_id == FinanceEntry.tenant_id,
                    Supplier.id == FinanceEntry.supplier_id,
                ),
            )
            .outerjoin(_Creator, _Creator.id == FinanceEntry.created_by)
            .where(FinanceEntry.tenant_id == tenant_id, FinanceEntry.id == entry_id)
        )
    ).first()
    if row is None:
        raise FinanceError("conta_nao_encontrada")
    entry, cat_name, party, creator = row
    rows = (
        await db.execute(
            _installment_query(tenant_id)
            .where(FinanceInstallment.entry_id == entry_id)
            .order_by(FinanceInstallment.number)
        )
    ).all()
    day = today()
    bases = [_installment_out(r, day) for r in rows]
    pays = await _payments(db, tenant_id, [b.id for b in bases])
    installments = [
        FinInstallmentDetailOut(**b.model_dump(), payments=pays.get(b.id, [])) for b in bases
    ]
    return FinEntryOut(
        id=entry.id,
        kind=entry.kind,
        description=entry.description,
        category_id=entry.category_id,
        category_name=cat_name,
        customer_id=entry.customer_id,
        supplier_id=entry.supplier_id,
        party_name=party,
        document=entry.document,
        notes=entry.notes,
        total=entry.total,
        paid_amount=sum((i.paid_amount for i in installments), ZERO),
        cancelled_at=entry.cancelled_at,
        cancel_reason=entry.cancel_reason,
        created_by_name=creator,
        created_at=entry.created_at,
        installments=installments,
    )


async def list_installments(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    kind: str | None,
    status: InstallmentFilter,
    date_from: date | None,
    date_to: date | None,
    q: str | None,
    cursor: str | None,
    limit: int,
) -> FinInstallmentPage:
    day = today()
    stmt = _installment_query(tenant_id)
    if kind is not None:
        stmt = stmt.where(FinanceEntry.kind == kind)
    if status == "abertas":
        stmt = stmt.where(FinanceInstallment.status == "aberta")
    elif status == "vencidas":
        stmt = stmt.where(FinanceInstallment.status == "aberta", FinanceInstallment.due_date < day)
    elif status == "pagas":
        stmt = stmt.where(FinanceInstallment.status == "paga")
    elif status == "canceladas":
        stmt = stmt.where(FinanceInstallment.status == "cancelada")
    if date_from is not None:
        stmt = stmt.where(FinanceInstallment.due_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(FinanceInstallment.due_date <= date_to)
    if q:
        pattern = like_pattern(" ".join(q.split()))
        stmt = stmt.where(
            or_(
                FinanceEntry.description.ilike(pattern),
                FinanceEntry.document.ilike(pattern),
                Customer.name.ilike(pattern),
                Supplier.name.ilike(pattern),
                Supplier.trade_name.ilike(pattern),
            )
        )
    if cursor is not None:
        values = decode_cursor(cursor, 2)
        try:
            if values is None:
                raise ValueError
            due, last = date.fromisoformat(values[0]), uuid.UUID(values[1])
        except (ValueError, TypeError, AttributeError):
            raise FinanceError("cursor_invalido") from None
        stmt = stmt.where(
            or_(
                FinanceInstallment.due_date > due,
                and_(FinanceInstallment.due_date == due, FinanceInstallment.id > last),
            )
        )
    rows = (
        await db.execute(
            stmt.order_by(FinanceInstallment.due_date, FinanceInstallment.id).limit(limit + 1)
        )
    ).all()
    page = rows[:limit]
    items = [_installment_out(r, day) for r in page]
    next_cursor = (
        encode_cursor([items[-1].due_date.isoformat(), str(items[-1].id)])
        if len(rows) > limit
        else None
    )
    return FinInstallmentPage(items=items, next_cursor=next_cursor)


async def summary(db: AsyncSession, tenant_id: uuid.UUID) -> FinSummaryOut:
    day = today()
    left = FinanceInstallment.amount - FinanceInstallment.paid_amount

    def soma(cond: Any) -> Any:
        return func.coalesce(func.sum(case((cond, left), else_=ZERO)), ZERO)

    due = FinanceInstallment.due_date
    rows = (
        await db.execute(
            select(
                FinanceEntry.kind,
                soma(due < day),
                func.count().filter(due < day),
                soma(due == day),
                soma(and_(due > day, due <= day + timedelta(days=7))),
                soma(and_(due > day, due <= day + timedelta(days=30))),
            )
            .join(
                FinanceEntry,
                and_(
                    FinanceEntry.tenant_id == FinanceInstallment.tenant_id,
                    FinanceEntry.id == FinanceInstallment.entry_id,
                ),
            )
            .where(FinanceInstallment.tenant_id == tenant_id, FinanceInstallment.status == "aberta")
            .group_by(FinanceEntry.kind)
        )
    ).all()
    first = day.replace(day=1)
    signed = case(
        (FinancePayment.kind == "baixa", FinancePayment.amount), else_=-FinancePayment.amount
    )
    settled: dict[str, Decimal] = dict(
        (
            await db.execute(
                select(FinanceEntry.kind, func.coalesce(func.sum(signed), ZERO))
                .join(
                    FinanceInstallment,
                    and_(
                        FinanceInstallment.tenant_id == FinancePayment.tenant_id,
                        FinanceInstallment.id == FinancePayment.installment_id,
                    ),
                )
                .join(
                    FinanceEntry,
                    and_(
                        FinanceEntry.tenant_id == FinanceInstallment.tenant_id,
                        FinanceEntry.id == FinanceInstallment.entry_id,
                    ),
                )
                .where(
                    FinancePayment.tenant_id == tenant_id,
                    FinancePayment.paid_on >= first,
                    FinancePayment.paid_on <= day,
                )
                .group_by(FinanceEntry.kind)
            )
        ).all()
    )
    by_kind = {r[0]: r for r in rows}

    def montar(kind: str) -> FinKindSummary:
        r = by_kind.get(kind)
        return FinKindSummary(
            overdue=r[1] if r else ZERO,
            overdue_count=r[2] if r else 0,
            due_today=r[3] if r else ZERO,
            next_7_days=r[4] if r else ZERO,
            next_30_days=r[5] if r else ZERO,
            settled_this_month=settled.get(kind, ZERO),
        )

    return FinSummaryOut(today=day, receber=montar("receber"), pagar=montar("pagar"))


# ---------- escrita ----------


async def _check_refs(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    kind: str,
    category_id: uuid.UUID | None,
    customer_id: uuid.UUID | None,
    supplier_id: uuid.UUID | None,
) -> None:
    if category_id is not None:
        cat = await db.scalar(
            select(FinanceCategory.kind).where(
                FinanceCategory.tenant_id == tenant_id, FinanceCategory.id == category_id
            )
        )
        if cat is None or cat != kind:
            raise FinanceError("categoria_nao_encontrada")
    if customer_id is not None:
        if kind != "receber":
            raise FinanceError("pessoa_nao_combina")
        found = await db.scalar(
            select(Customer.id).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
        )
        if found is None:
            raise FinanceError("cliente_nao_encontrado")
    if supplier_id is not None:
        if kind != "pagar":
            raise FinanceError("pessoa_nao_combina")
        found = await db.scalar(
            select(Supplier.id).where(Supplier.tenant_id == tenant_id, Supplier.id == supplier_id)
        )
        if found is None:
            raise FinanceError("fornecedor_nao_encontrado")


async def create_entry(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: FinEntryCreate, key: str
) -> tuple[FinEntryOut, bool]:
    body_hash = _hash(body)

    async def replay() -> uuid.UUID | None:
        found = (
            await db.execute(
                select(FinanceEntry.id, FinanceEntry.request_hash).where(
                    FinanceEntry.tenant_id == tenant_id, FinanceEntry.idempotency_key == key
                )
            )
        ).first()
        if found is None:
            return None
        if found[1] != body_hash:
            raise FinanceError("chave_idempotencia_reutilizada")
        return found[0]

    existing = await replay()
    if existing is not None:
        return await get_entry(db, tenant_id, existing), False
    await _check_refs(
        db, tenant_id, body.kind, body.category_id, body.customer_id, body.supplier_id
    )
    now = utcnow()
    total = sum((i.amount for i in body.installments), ZERO)
    entry = FinanceEntry(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        kind=body.kind,
        description=body.description,
        category_id=body.category_id,
        customer_id=body.customer_id,
        supplier_id=body.supplier_id,
        document=body.document,
        notes=body.notes,
        total=total,
        idempotency_key=key,
        request_hash=body_hash,
        created_by=actor.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(entry)
    await db.flush()
    for n, i in enumerate(body.installments, start=1):
        db.add(
            FinanceInstallment(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                entry_id=entry.id,
                number=n,
                due_date=i.due_date,
                amount=i.amount,
                paid_amount=ZERO,
                status="aberta",
                updated_at=now,
            )
        )
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.FINANCEIRO_CONTA_CRIADA,
        entity_type="conta_financeira",
        entity_id=entry.id,
        changes={
            "tipo": body.kind,
            "descricao": body.description,
            "total": str(total),
            "parcelas": len(body.installments),
        },
    )
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) != "uq_finance_entries_idempotencia":
            raise
        existing = await replay()
        if existing is None:
            raise
        return await get_entry(db, tenant_id, existing), False
    return await get_entry(db, tenant_id, entry.id), True


async def _lock_entry(db: AsyncSession, tenant_id: uuid.UUID, entry_id: uuid.UUID) -> FinanceEntry:
    entry = await db.scalar(
        select(FinanceEntry)
        .where(FinanceEntry.tenant_id == tenant_id, FinanceEntry.id == entry_id)
        .with_for_update()
    )
    if entry is None:
        raise FinanceError("conta_nao_encontrada")
    return entry


async def update_entry(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, entry_id: uuid.UUID, body: FinEntryUpdate
) -> FinEntryOut:
    entry = await _lock_entry(db, tenant_id, entry_id)
    if entry.cancelled_at is not None:
        raise FinanceError("conta_cancelada")
    sent = body.model_dump(exclude_unset=True)
    target = {
        "category_id": sent.get("category_id", entry.category_id),
        "customer_id": sent.get("customer_id", entry.customer_id),
        "supplier_id": sent.get("supplier_id", entry.supplier_id),
    }
    await _check_refs(db, tenant_id, entry.kind, **target)
    changes: dict[str, Any] = {}
    for field, value in sent.items():
        before = getattr(entry, field)
        if before != value:
            changes[field] = {"antes": _txt(before), "depois": _txt(value)}
            setattr(entry, field, value)
    if changes:
        entry.updated_at = utcnow()
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.FINANCEIRO_CONTA_ALTERADA,
            entity_type="conta_financeira",
            entity_id=entry.id,
            changes=changes,
        )
    await db.commit()
    return await get_entry(db, tenant_id, entry_id)


def _txt(v: Any) -> Any:
    return str(v) if isinstance(v, uuid.UUID | date | Decimal) else v


async def cancel_entry(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    entry_id: uuid.UUID,
    body: FinEntryCancelIn,
) -> FinEntryOut:
    entry = await _lock_entry(db, tenant_id, entry_id)
    if entry.cancelled_at is not None:
        await db.rollback()
        return await get_entry(db, tenant_id, entry_id)  # reenvio: já cancelada
    installments = (
        await db.scalars(
            select(FinanceInstallment)
            .where(
                FinanceInstallment.tenant_id == tenant_id,
                FinanceInstallment.entry_id == entry_id,
            )
            .with_for_update()
        )
    ).all()
    if any(i.paid_amount > 0 for i in installments):
        raise FinanceError("conta_com_baixa")
    now = utcnow()
    entry.cancelled_at = now
    entry.cancelled_by = actor.user_id
    entry.cancel_reason = body.reason
    entry.updated_at = now
    for i in installments:
        i.status = "cancelada"
        i.updated_at = now
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.FINANCEIRO_CONTA_CANCELADA,
        entity_type="conta_financeira",
        entity_id=entry.id,
        changes={"descricao": entry.description, "total": str(entry.total)},
        reason=body.reason,
    )
    await db.commit()
    return await get_entry(db, tenant_id, entry_id)


async def _lock_installment(
    db: AsyncSession, tenant_id: uuid.UUID, installment_id: uuid.UUID
) -> FinanceInstallment:
    inst = await db.scalar(
        select(FinanceInstallment)
        .where(FinanceInstallment.tenant_id == tenant_id, FinanceInstallment.id == installment_id)
        .with_for_update()
    )
    if inst is None:
        raise FinanceError("parcela_nao_encontrada")
    return inst


async def update_installment(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    installment_id: uuid.UUID,
    body: FinInstallmentUpdate,
) -> FinInstallmentDetailOut:
    inst = await _lock_installment(db, tenant_id, installment_id)
    if inst.status != "aberta":
        raise FinanceError("parcela_nao_aberta")
    if inst.due_date != body.due_date:
        before = inst.due_date
        inst.due_date = body.due_date
        inst.updated_at = utcnow()
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.FINANCEIRO_VENCIMENTO_ALTERADO,
            entity_type="parcela_financeira",
            entity_id=inst.id,
            changes={"vencimento": {"antes": str(before), "depois": str(body.due_date)}},
        )
    await db.commit()
    return await get_installment(db, tenant_id, installment_id)


async def pay(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    installment_id: uuid.UUID,
    body: FinPaymentIn,
    key: str,
) -> tuple[FinInstallmentDetailOut, bool]:
    """Baixa (total ou parcial). Devolve a parcela e se a baixa foi lançada agora."""
    body_hash = _hash(body) + str(installment_id)
    body_hash = hashlib.sha256(body_hash.encode()).hexdigest()

    async def replay() -> uuid.UUID | None:
        found = (
            await db.execute(
                select(FinancePayment.installment_id, FinancePayment.request_hash).where(
                    FinancePayment.tenant_id == tenant_id, FinancePayment.idempotency_key == key
                )
            )
        ).first()
        if found is None:
            return None
        if found[1] != body_hash:
            raise FinanceError("chave_idempotencia_reutilizada")
        return found[0]

    existing = await replay()
    if existing is not None:
        return await get_installment(db, tenant_id, existing), False
    if body.paid_on > today():
        raise FinanceError("data_futura")
    inst = await _lock_installment(db, tenant_id, installment_id)
    if inst.status != "aberta":
        raise FinanceError("parcela_nao_aberta")
    inst.paid_amount, inst.status = apply_payment(inst.amount, inst.paid_amount, body.amount)
    inst.updated_at = utcnow()
    payment = FinancePayment(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        installment_id=inst.id,
        kind="baixa",
        amount=body.amount,
        paid_on=body.paid_on,
        method=body.method,
        note=body.note,
        idempotency_key=key,
        request_hash=body_hash,
        created_by=actor.user_id,
        created_at=utcnow(),
    )
    db.add(payment)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.FINANCEIRO_BAIXA,
        entity_type="parcela_financeira",
        entity_id=inst.id,
        changes={
            "valor": str(body.amount),
            "data": str(body.paid_on),
            "forma": body.method,
            "situacao": inst.status,
        },
    )
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) != "uq_finance_payments_idempotencia":
            raise
        existing = await replay()
        if existing is None:
            raise
        return await get_installment(db, tenant_id, existing), False
    return await get_installment(db, tenant_id, installment_id), True


async def reverse(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, payment_id: uuid.UUID, body: FinReverseIn
) -> FinInstallmentDetailOut:
    original = await db.scalar(
        select(FinancePayment).where(
            FinancePayment.tenant_id == tenant_id,
            FinancePayment.id == payment_id,
            FinancePayment.kind == "baixa",
        )
    )
    if original is None:
        raise FinanceError("baixa_nao_encontrada")
    inst = await _lock_installment(db, tenant_id, original.installment_id)
    already = await db.scalar(
        select(FinancePayment.id).where(
            FinancePayment.tenant_id == tenant_id, FinancePayment.reverses_id == original.id
        )
    )
    if already is not None:
        raise FinanceError("baixa_ja_estornada")
    inst.paid_amount = inst.paid_amount - original.amount
    inst.status = "aberta"
    inst.updated_at = utcnow()
    db.add(
        FinancePayment(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            installment_id=inst.id,
            kind="estorno",
            amount=original.amount,
            paid_on=today(),
            reverses_id=original.id,
            reason=body.reason,
            created_by=actor.user_id,
            created_at=utcnow(),
        )
    )
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.FINANCEIRO_ESTORNO,
        entity_type="parcela_financeira",
        entity_id=inst.id,
        changes={"baixa": str(original.id), "valor": str(original.amount)},
        reason=body.reason,
    )
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) == "uq_finance_payments_estorno":
            raise FinanceError("baixa_ja_estornada") from None
        raise
    return await get_installment(db, tenant_id, inst.id)
