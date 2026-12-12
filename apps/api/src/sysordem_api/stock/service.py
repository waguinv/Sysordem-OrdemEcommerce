"""Regras do estoque (ADR-0019).

Invariante: para toda variante, físico ≥ reservas ativas e não vencidas. Toda operação que
pode reduzir o disponível trava antes as linhas de saldo envolvidas, em ordem de variante, e
só depois soma as reservas; assim duas vendas da última peça não passam juntas.

Funções de reserva não fazem commit: rodam dentro da transação de quem chama (pedido, PDV).
Lançamento manual e estorno fazem o próprio commit (precisam tratar a corrida de idempotência).
"""

import base64
import binascii
import hashlib
import json
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Integer,
    cast,
    exists,
    func,
    literal,
    or_,
    select,
    text,
    tuple_,
)
from sqlalchemy.dialects.postgresql import ARRAY, aggregate_order_by
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.catalog.models import (
    Attribute,
    AttributeValue,
    Product,
    ProductAttribute,
    Variant,
    VariantValue,
)
from sysordem_api.catalog.schemas import VariantOption
from sysordem_api.db import utcnow
from sysordem_api.stock.models import (
    Balance,
    Movement,
    MovementItem,
    Reservation,
    ReservationItem,
    Warehouse,
)
from sysordem_api.stock.schemas import (
    DISCRETE_UNITS,
    BalanceOut,
    BalancePage,
    CountCreate,
    EntryCreate,
    MovementItemOut,
    MovementOut,
    MovementPage,
    MovementSummary,
    OutCreate,
    WarehouseOut,
)

DEFAULT_WAREHOUSE_NAME = "Principal"
DEFAULT_RESERVATION_TTL = timedelta(minutes=30)
MAX_RESERVATION_TTL = timedelta(days=7)
ZERO = Decimal("0")


class StockError(Exception):
    """Regra do estoque violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


def _constraint(e: IntegrityError) -> str | None:
    return getattr(getattr(e.orig, "diag", None), "constraint_name", None)


# ---------- depósito ----------


async def default_warehouse(db: AsyncSession, tenant_id: uuid.UUID) -> Warehouse:
    """O Principal da empresa, criado na primeira vez (índice único resolve a corrida)."""
    found = await db.scalar(
        select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.is_default)
    )
    if found is not None:
        return found
    await db.execute(
        pg_insert(Warehouse)
        .values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            name=DEFAULT_WAREHOUSE_NAME,
            is_default=True,
            created_at=utcnow(),
        )
        .on_conflict_do_nothing(index_elements=["tenant_id"], index_where=text("is_default"))
    )
    created = await db.scalar(
        select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.is_default)
    )
    if created is None:  # pragma: no cover - o índice único garante
        raise RuntimeError("depósito padrão não criado")
    return created


async def _warehouse(
    db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID | None
) -> Warehouse:
    if warehouse_id is None:
        return await default_warehouse(db, tenant_id)
    found = await db.scalar(
        select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.id == warehouse_id)
    )
    if found is None:
        raise StockError("deposito_nao_encontrado")
    return found


def _warehouse_out(w: Warehouse) -> WarehouseOut:
    return WarehouseOut(id=w.id, name=w.name, is_default=w.is_default)


async def list_warehouses(db: AsyncSession, tenant_id: uuid.UUID) -> list[WarehouseOut]:
    await default_warehouse(db, tenant_id)
    await db.commit()
    rows = await db.scalars(
        select(Warehouse)
        .where(Warehouse.tenant_id == tenant_id)
        .order_by(Warehouse.is_default.desc(), Warehouse.name)
    )
    return [_warehouse_out(w) for w in rows]


# ---------- variantes, travas e disponível ----------


@dataclass(frozen=True)
class _VariantInfo:
    id: uuid.UUID
    sku: str
    product_name: str
    unit: str


async def _variants(
    db: AsyncSession, tenant_id: uuid.UUID, ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, _VariantInfo]:
    wanted = set(ids)
    rows = (
        await db.execute(
            select(Variant.id, Variant.sku, Product.name, Product.unit)
            .join(Product, Product.id == Variant.product_id)
            .where(Variant.tenant_id == tenant_id, Variant.id.in_(wanted))
        )
    ).all()
    found = {vid: _VariantInfo(vid, sku, name, unit) for vid, sku, name, unit in rows}
    if len(found) != len(wanted):
        raise StockError(
            "variante_nao_encontrada", [{"variant_id": str(v)} for v in sorted(wanted - set(found))]
        )
    return found


def _check_whole(info: dict[uuid.UUID, _VariantInfo], quantities: dict[uuid.UUID, Decimal]) -> None:
    """Unidade contada em peças não aceita casa decimal."""
    bad = [
        {"variant_id": str(v), "unit": info[v].unit}
        for v, q in quantities.items()
        if info[v].unit in DISCRETE_UNITS and q != q.to_integral_value()
    ]
    if bad:
        raise StockError("quantidade_fracionada", bad)


async def _lock_balances(
    db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID, ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, Balance]:
    """Cria o saldo zero que falta e trava as linhas, sempre na mesma ordem (sem impasse)."""
    ordered = sorted(set(ids))
    now = utcnow()
    await db.execute(
        pg_insert(Balance)
        .values(
            [
                {
                    "warehouse_id": warehouse_id,
                    "variant_id": v,
                    "tenant_id": tenant_id,
                    "on_hand": ZERO,
                    "updated_at": now,
                }
                for v in ordered
            ]
        )
        .on_conflict_do_nothing(index_elements=["warehouse_id", "variant_id"])
    )
    rows = await db.scalars(
        select(Balance)
        .where(
            Balance.tenant_id == tenant_id,
            Balance.warehouse_id == warehouse_id,
            Balance.variant_id.in_(ordered),
        )
        .order_by(Balance.variant_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {b.variant_id: b for b in rows}


def _valid_reservations(tenant_id: uuid.UUID, now: datetime) -> list[ColumnElement[bool]]:
    return [
        Reservation.tenant_id == tenant_id,
        Reservation.status == "ativa",
        Reservation.expires_at > now,
    ]


async def _reserved(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    ids: Iterable[uuid.UUID],
    *,
    exclude: uuid.UUID | None = None,
) -> dict[uuid.UUID, Decimal]:
    query = (
        select(ReservationItem.variant_id, func.sum(ReservationItem.quantity))
        .join(Reservation, Reservation.id == ReservationItem.reservation_id)
        .where(
            *_valid_reservations(tenant_id, utcnow()),
            Reservation.warehouse_id == warehouse_id,
            ReservationItem.variant_id.in_(set(ids)),
        )
        .group_by(ReservationItem.variant_id)
    )
    if exclude is not None:
        query = query.where(Reservation.id != exclude)
    return {v: q for v, q in (await db.execute(query)).all()}


def _shortages(
    balances: dict[uuid.UUID, Balance],
    reserved: dict[uuid.UUID, Decimal],
    deltas: dict[uuid.UUID, Decimal],
) -> list[dict[str, str]]:
    out = []
    for v, delta in sorted(deltas.items()):
        if delta >= 0:
            continue
        available = balances[v].on_hand - reserved.get(v, ZERO)
        if available + delta < 0:
            out.append(
                {
                    "variant_id": str(v),
                    "available": str(max(available, ZERO)),
                    "requested": str(-delta),
                }
            )
    return out


async def _post(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    warehouse: Warehouse,
    *,
    type_: str,
    lines: dict[uuid.UUID, tuple[Decimal, Decimal | None]],
    balances: dict[uuid.UUID, Balance],
    actor: Actor,
    reason: str | None = None,
    source: tuple[str, uuid.UUID] | None = None,
    reverses_id: uuid.UUID | None = None,
    idempotency: tuple[str, str] | None = None,
) -> Movement:
    """Grava o movimento e atualiza o físico. Saldos já travados e disponível já conferido."""
    now = utcnow()
    movement = Movement(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        warehouse_id=warehouse.id,
        type=type_,
        reason=reason,
        source_type=source[0] if source else None,
        source_id=source[1] if source else None,
        reverses_id=reverses_id,
        idempotency_key=idempotency[0] if idempotency else None,
        request_hash=idempotency[1] if idempotency else None,
        created_by=actor.user_id,
        created_at=now,
    )
    db.add(movement)
    await db.flush()
    for variant_id, (delta, unit_cost) in sorted(lines.items()):
        balance = balances[variant_id]
        balance.on_hand += delta
        balance.updated_at = now
        db.add(
            MovementItem(
                movement_id=movement.id,
                variant_id=variant_id,
                tenant_id=tenant_id,
                quantity=delta,
                unit_cost=unit_cost,
                on_hand_after=balance.on_hand,
            )
        )
    await db.flush()
    return movement


# ---------- lançamento manual ----------


def request_hash(body: EntryCreate | OutCreate | CountCreate) -> str:
    raw = json.dumps(body.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


async def _replay(
    db: AsyncSession, tenant_id: uuid.UUID, key: str, body_hash: str
) -> uuid.UUID | None:
    found = (
        await db.execute(
            select(Movement.id, Movement.request_hash).where(
                Movement.tenant_id == tenant_id, Movement.idempotency_key == key
            )
        )
    ).first()
    if found is None:
        return None
    if found[1] != body_hash:
        raise StockError("chave_idempotencia_reutilizada")
    return found[0]


async def create_movement(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    body: EntryCreate | OutCreate | CountCreate,
    *,
    actor: Actor,
    idempotency_key: str,
    show_cost: bool,
) -> tuple[MovementOut, bool]:
    """Entrada, saída manual ou ajuste por contagem. Devolve (movimento, criado agora)."""
    body_hash = request_hash(body)
    existing = await _replay(db, tenant_id, idempotency_key, body_hash)
    if existing is not None:
        return await get_movement(db, tenant_id, existing, show_cost=show_cost), False

    warehouse = await _warehouse(db, tenant_id, body.warehouse_id)
    ids = [i.variant_id for i in body.items]
    info = await _variants(db, tenant_id, ids)
    if isinstance(body, CountCreate):
        _check_whole(info, {i.variant_id: i.counted for i in body.items})
    else:
        _check_whole(info, {i.variant_id: i.quantity for i in body.items})

    balances = await _lock_balances(db, tenant_id, warehouse.id, ids)
    lines: dict[uuid.UUID, tuple[Decimal, Decimal | None]]
    if isinstance(body, EntryCreate):
        lines = {i.variant_id: (i.quantity, i.unit_cost) for i in body.items}
    elif isinstance(body, OutCreate):
        lines = {i.variant_id: (-i.quantity, None) for i in body.items}
    else:
        lines = {
            i.variant_id: (i.counted - balances[i.variant_id].on_hand, None)
            for i in body.items
            if i.counted != balances[i.variant_id].on_hand
        }
    deltas = {v: d for v, (d, _) in lines.items()}
    if any(d < 0 for d in deltas.values()):
        reserved = await _reserved(db, tenant_id, warehouse.id, deltas)
        short = _shortages(balances, reserved, deltas)
        if short:
            await db.rollback()
            raise StockError("saldo_insuficiente", short)

    before = {v: balances[v].on_hand for v in lines}
    movement = await _post(
        db,
        tenant_id,
        warehouse,
        type_=body.type,
        lines=lines,
        balances=balances,
        actor=actor,
        reason=body.reason,
        idempotency=(idempotency_key, body_hash),
    )
    if isinstance(body, CountCreate):
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.ESTOQUE_AJUSTADO,
            entity_type="movimento_estoque",
            entity_id=movement.id,
            changes={
                "itens": [
                    {
                        "sku": info[v].sku,
                        "antes": str(before[v]),
                        "depois": str(balances[v].on_hand),
                    }
                    for v in sorted(lines)
                ]
            },
            reason=body.reason,
        )
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) != "uq_stock_movements_idempotencia":
            raise
        # Corrida: outra requisição com a mesma chave gravou primeiro.
        existing = await _replay(db, tenant_id, idempotency_key, body_hash)
        if existing is None:  # pragma: no cover
            raise
        return await get_movement(db, tenant_id, existing, show_cost=show_cost), False
    return await get_movement(db, tenant_id, movement.id, show_cost=show_cost), True


async def reverse_movement(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    movement_id: uuid.UUID,
    *,
    reason: str,
    actor: Actor,
    show_cost: bool,
) -> MovementOut:
    original = await db.scalar(
        select(Movement).where(Movement.tenant_id == tenant_id, Movement.id == movement_id)
    )
    if original is None:
        raise StockError("movimento_nao_encontrado")
    if original.type in ("estorno", "venda"):
        raise StockError("movimento_nao_estornavel")
    if await _reversed_by(db, tenant_id, movement_id) is not None:
        raise StockError("movimento_ja_estornado")
    items = (
        await db.scalars(select(MovementItem).where(MovementItem.movement_id == movement_id))
    ).all()
    warehouse = await _warehouse(db, tenant_id, original.warehouse_id)
    lines = {i.variant_id: (-i.quantity, i.unit_cost) for i in items}
    balances = await _lock_balances(db, tenant_id, warehouse.id, lines) if lines else {}
    deltas = {v: d for v, (d, _) in lines.items()}
    if any(d < 0 for d in deltas.values()):
        reserved = await _reserved(db, tenant_id, warehouse.id, deltas)
        short = _shortages(balances, reserved, deltas)
        if short:
            await db.rollback()
            raise StockError("saldo_insuficiente", short)
    reversal = await _post(
        db,
        tenant_id,
        warehouse,
        type_="estorno",
        lines=lines,
        balances=balances,
        actor=actor,
        reason=reason,
        reverses_id=movement_id,
    )
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.ESTOQUE_ESTORNADO,
        entity_type="movimento_estoque",
        entity_id=movement_id,
        changes={"tipo": original.type, "estorno_id": str(reversal.id)},
        reason=reason,
    )
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) == "uq_stock_movements_estorno":
            raise StockError("movimento_ja_estornado") from None
        raise
    return await get_movement(db, tenant_id, reversal.id, show_cost=show_cost)


# ---------- leitura de movimentos ----------


async def _reversed_by(
    db: AsyncSession, tenant_id: uuid.UUID, movement_id: uuid.UUID
) -> uuid.UUID | None:
    return await db.scalar(
        select(Movement.id).where(
            Movement.tenant_id == tenant_id, Movement.reverses_id == movement_id
        )
    )


async def get_movement(
    db: AsyncSession, tenant_id: uuid.UUID, movement_id: uuid.UUID, *, show_cost: bool
) -> MovementOut:
    row = (
        await db.execute(
            select(Movement, Warehouse)
            .join(Warehouse, Warehouse.id == Movement.warehouse_id)
            .where(Movement.tenant_id == tenant_id, Movement.id == movement_id)
        )
    ).first()
    if row is None:
        raise StockError("movimento_nao_encontrado")
    movement, warehouse = row
    items = (
        await db.execute(
            select(MovementItem, Variant.sku, Product.name)
            .join(Variant, Variant.id == MovementItem.variant_id)
            .join(Product, Product.id == Variant.product_id)
            .where(MovementItem.tenant_id == tenant_id, MovementItem.movement_id == movement_id)
            .order_by(func.lower(Product.name), Variant.sku)
        )
    ).all()
    return MovementOut(
        id=movement.id,
        type=movement.type,  # type: ignore[arg-type]
        warehouse=_warehouse_out(warehouse),
        reason=movement.reason,
        source_type=movement.source_type,
        source_id=movement.source_id,
        reverses_id=movement.reverses_id,
        reversed_by_id=await _reversed_by(db, tenant_id, movement_id),
        created_by=movement.created_by,
        created_at=movement.created_at,
        items=[
            MovementItemOut(
                variant_id=item.variant_id,
                sku=sku,
                product_name=name,
                quantity=item.quantity,
                unit_cost=item.unit_cost if show_cost else None,
                on_hand_after=item.on_hand_after,
            )
            for item, sku, name in items
        ],
    )


def _encode(values: list[Any]) -> str:
    raw = json.dumps(values, ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(cursor: str, size: int) -> list[Any]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        values = json.loads(raw)
    except (ValueError, TypeError, binascii.Error):
        raise StockError("cursor_invalido") from None
    if not isinstance(values, list) or len(values) != size:
        raise StockError("cursor_invalido")
    return values


async def list_movements(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    variant_id: uuid.UUID | None,
    type_: str | None,
    limit: int,
    cursor: str | None,
) -> MovementPage:
    reversal = aliased(Movement)
    item_count = (
        select(func.count())
        .where(MovementItem.movement_id == Movement.id)
        .correlate(Movement)
        .scalar_subquery()
    )
    reversed_by = (
        select(reversal.id)
        .where(reversal.reverses_id == Movement.id)
        .correlate(Movement)
        .scalar_subquery()
    )
    query = (
        select(Movement, item_count, reversed_by)
        .where(Movement.tenant_id == tenant_id)
        .order_by(Movement.created_at.desc(), Movement.id.desc())
        .limit(limit + 1)
    )
    if variant_id is not None:
        query = query.where(
            exists().where(
                MovementItem.movement_id == Movement.id, MovementItem.variant_id == variant_id
            )
        )
    if type_ is not None:
        query = query.where(Movement.type == type_)
    if cursor:
        at, mid = _decode(cursor, 2)
        try:
            after = (datetime.fromisoformat(str(at)), uuid.UUID(str(mid)))
        except ValueError:
            raise StockError("cursor_invalido") from None
        query = query.where(tuple_(Movement.created_at, Movement.id) < tuple_(*after))
    rows = (await db.execute(query)).all()
    page = rows[:limit]
    items = [
        MovementSummary(
            id=m.id,
            type=m.type,
            warehouse_id=m.warehouse_id,
            reason=m.reason,
            reverses_id=m.reverses_id,
            reversed_by_id=rev,
            created_by=m.created_by,
            created_at=m.created_at,
            item_count=count,
        )
        for m, count, rev in page
    ]
    last = page[-1][0] if page else None
    next_cursor = (
        _encode([last.created_at.isoformat(), str(last.id)])
        if last is not None and len(rows) > limit
        else None
    )
    return MovementPage(items=items, next_cursor=next_cursor)


# ---------- saldos ----------


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def _options(
    db: AsyncSession, tenant_id: uuid.UUID, variant_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[VariantOption]]:
    if not variant_ids:
        return {}
    rows = (
        await db.execute(
            select(
                VariantValue.variant_id,
                Attribute.id,
                Attribute.name,
                AttributeValue.id,
                AttributeValue.value,
                AttributeValue.swatch,
            )
            .join(AttributeValue, AttributeValue.id == VariantValue.value_id)
            .join(Attribute, Attribute.id == AttributeValue.attribute_id)
            .join(Variant, Variant.id == VariantValue.variant_id)
            .join(
                ProductAttribute,
                (ProductAttribute.product_id == Variant.product_id)
                & (ProductAttribute.attribute_id == Attribute.id),
            )
            .where(VariantValue.tenant_id == tenant_id, VariantValue.variant_id.in_(variant_ids))
            .order_by(ProductAttribute.position)
        )
    ).all()
    out: dict[uuid.UUID, list[VariantOption]] = {}
    for vid, a_id, a_name, v_id, value, swatch in rows:
        out.setdefault(vid, []).append(
            VariantOption(
                attribute_id=a_id, attribute=a_name, value_id=v_id, value=value, swatch=swatch
            )
        )
    return out


async def list_balances(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    q: str | None,
    product_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
    only_available: bool,
    limit: int,
    cursor: str | None,
) -> BalancePage:
    warehouse = await _warehouse(db, tenant_id, warehouse_id)
    await db.commit()  # o Principal pode ter acabado de nascer
    now = utcnow()

    # Ordem da grade: posições dos valores, na ordem dos atributos do produto.
    grade = (
        select(
            VariantValue.variant_id.label("variant_id"),
            func.array_agg(
                aggregate_order_by(AttributeValue.position, ProductAttribute.position)
            ).label("key"),
        )
        .join(AttributeValue, AttributeValue.id == VariantValue.value_id)
        .join(Variant, Variant.id == VariantValue.variant_id)
        .join(
            ProductAttribute,
            (ProductAttribute.product_id == Variant.product_id)
            & (ProductAttribute.attribute_id == AttributeValue.attribute_id),
        )
        .where(VariantValue.tenant_id == tenant_id)
        .group_by(VariantValue.variant_id)
        .subquery()
    )
    grade_key = func.coalesce(grade.c.key, cast(literal([], ARRAY(Integer)), ARRAY(Integer)))
    reserved = func.coalesce(
        select(func.sum(ReservationItem.quantity))
        .join(Reservation, Reservation.id == ReservationItem.reservation_id)
        .where(
            *_valid_reservations(tenant_id, now),
            Reservation.warehouse_id == warehouse.id,
            ReservationItem.variant_id == Variant.id,
        )
        .correlate(Variant)
        .scalar_subquery(),
        ZERO,
    )
    on_hand = func.coalesce(Balance.on_hand, ZERO)
    name_key = func.lower(Product.name)
    query = (
        select(
            Variant.id,
            Variant.sku,
            Product.id,
            Product.code,
            Product.name,
            Product.unit,
            on_hand,
            reserved,
            name_key,
            grade_key,
        )
        .join(Product, Product.id == Variant.product_id)
        .outerjoin(grade, grade.c.variant_id == Variant.id)
        .outerjoin(
            Balance, (Balance.variant_id == Variant.id) & (Balance.warehouse_id == warehouse.id)
        )
        .where(Variant.tenant_id == tenant_id)
        .order_by(name_key, Product.id, grade_key, Variant.id)
        .limit(limit + 1)
    )
    if product_id is not None:
        query = query.where(Variant.product_id == product_id)
    if only_available:
        query = query.where(on_hand - reserved > 0)
    if q and q.strip():
        pattern = _like(q.strip())
        query = query.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Variant.sku.ilike(pattern, escape="\\"),
                Variant.barcode.ilike(pattern, escape="\\"),
            )
        )
    if cursor:
        name, pid, key, vid = _decode(cursor, 4)
        try:
            after_key = [int(k) for k in key]
            after = (str(name), uuid.UUID(str(pid)), uuid.UUID(str(vid)))
        except (ValueError, TypeError):
            raise StockError("cursor_invalido") from None
        query = query.where(
            tuple_(name_key, Product.id, grade_key, Variant.id)
            > tuple_(
                literal(after[0]),
                literal(after[1]),
                cast(literal(after_key, ARRAY(Integer)), ARRAY(Integer)),
                literal(after[2]),
            )
        )
    rows = (await db.execute(query)).all()
    page = rows[:limit]
    options = await _options(db, tenant_id, [r[0] for r in page])
    items = [
        BalanceOut(
            variant_id=vid,
            product_id=pid,
            product_code=code,
            product_name=name,
            sku=sku,
            options=options.get(vid, []),
            unit=unit,
            warehouse_id=warehouse.id,
            on_hand=oh,
            reserved=res,
            available=max(oh - res, ZERO),
        )
        for vid, sku, pid, code, name, unit, oh, res, _, _ in page
    ]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1]
        next_cursor = _encode([last[8], str(last[2]), list(last[9]), str(last[0])])
    return BalancePage(items=items, next_cursor=next_cursor)


# ---------- reservas (chamadas pelos pedidos, loja e PDV; sem commit) ----------


@dataclass(frozen=True)
class ReservationView:
    id: uuid.UUID
    status: str
    expires_at: datetime
    movement_id: uuid.UUID | None
    items: dict[uuid.UUID, Decimal]


async def _reservation_view(db: AsyncSession, r: Reservation) -> ReservationView:
    items = (
        await db.execute(
            select(ReservationItem.variant_id, ReservationItem.quantity).where(
                ReservationItem.reservation_id == r.id
            )
        )
    ).all()
    return ReservationView(r.id, r.status, r.expires_at, r.movement_id, dict(items))


async def reserve(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    source_type: str,
    source_id: uuid.UUID,
    items: dict[uuid.UUID, Decimal],
    actor: Actor,
    ttl: timedelta | None = None,
    warehouse_id: uuid.UUID | None = None,
) -> ReservationView:
    """Separa estoque para uma origem (pedido, carrinho). Repetir a mesma origem devolve a
    reserva existente. Toda reserva vence: padrão 30 min, máximo 7 dias."""
    ttl = DEFAULT_RESERVATION_TTL if ttl is None else ttl
    if not timedelta(0) < ttl <= MAX_RESERVATION_TTL:
        raise StockError("validade_invalida")
    if not items or any(q <= 0 for q in items.values()):
        raise StockError("quantidade_invalida")
    existing = await db.scalar(
        select(Reservation).where(
            Reservation.tenant_id == tenant_id,
            Reservation.source_type == source_type,
            Reservation.source_id == source_id,
        )
    )
    if existing is not None:
        return await _reservation_view(db, existing)

    warehouse = await _warehouse(db, tenant_id, warehouse_id)
    info = await _variants(db, tenant_id, items)
    _check_whole(info, items)
    balances = await _lock_balances(db, tenant_id, warehouse.id, items)
    reserved = await _reserved(db, tenant_id, warehouse.id, items)
    short = _shortages(balances, reserved, {v: -q for v, q in items.items()})
    if short:
        raise StockError("saldo_insuficiente", short)
    now = utcnow()
    reservation = Reservation(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        warehouse_id=warehouse.id,
        source_type=source_type,
        source_id=source_id,
        status="ativa",
        expires_at=now + ttl,
        created_by=actor.user_id,
        created_at=now,
    )
    db.add(reservation)
    await db.flush()
    for v, q in sorted(items.items()):
        db.add(
            ReservationItem(
                reservation_id=reservation.id, variant_id=v, tenant_id=tenant_id, quantity=q
            )
        )
    await db.flush()
    return await _reservation_view(db, reservation)


async def _reservation_for_update(
    db: AsyncSession, tenant_id: uuid.UUID, reservation_id: uuid.UUID
) -> Reservation:
    found = await db.scalar(
        select(Reservation)
        .where(Reservation.tenant_id == tenant_id, Reservation.id == reservation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if found is None:
        raise StockError("reserva_nao_encontrada")
    return found


async def release(
    db: AsyncSession, tenant_id: uuid.UUID, reservation_id: uuid.UUID
) -> ReservationView:
    """Libera (pedido cancelado, pagamento expirado). Repetir não muda nada."""
    r = await _reservation_for_update(db, tenant_id, reservation_id)
    if r.status == "confirmada":
        raise StockError("reserva_ja_confirmada")
    if r.status == "ativa":
        r.status = "liberada"
        r.closed_at = utcnow()
        await db.flush()
    return await _reservation_view(db, r)


async def confirm(
    db: AsyncSession, tenant_id: uuid.UUID, reservation_id: uuid.UUID, *, actor: Actor
) -> ReservationView:
    """Baixa a reserva: lança `venda` e encerra. Repetir devolve a mesma baixa.

    Reserva ativa mas já vencida ainda pode ser confirmada se houver disponível sem ela.
    """
    r = await _reservation_for_update(db, tenant_id, reservation_id)
    if r.status == "confirmada":
        return await _reservation_view(db, r)
    if r.status != "ativa":
        raise StockError("reserva_encerrada")
    view = await _reservation_view(db, r)
    warehouse = await _warehouse(db, tenant_id, r.warehouse_id)
    balances = await _lock_balances(db, tenant_id, warehouse.id, view.items)
    reserved = await _reserved(db, tenant_id, warehouse.id, view.items, exclude=r.id)
    deltas = {v: -q for v, q in view.items.items()}
    short = _shortages(balances, reserved, deltas)
    if short:
        raise StockError("saldo_insuficiente", short)
    movement = await _post(
        db,
        tenant_id,
        warehouse,
        type_="venda",
        lines={v: (d, None) for v, d in deltas.items()},
        balances=balances,
        actor=actor,
        source=(r.source_type, r.source_id),
    )
    r.status = "confirmada"
    r.movement_id = movement.id
    r.closed_at = utcnow()
    await db.flush()
    return await _reservation_view(db, r)


async def expire_due(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Marca como vencidas as reservas ativas que passaram da validade (limpeza; o disponível
    já as ignora). Devolve quantas."""
    now = utcnow()
    due = (
        await db.scalars(
            select(Reservation)
            .where(
                Reservation.tenant_id == tenant_id,
                Reservation.status == "ativa",
                Reservation.expires_at <= now,
            )
            .with_for_update(skip_locked=True)
        )
    ).all()
    for r in due:
        r.status = "vencida"
        r.closed_at = now
    await db.flush()
    return len(due)


# ---------- reconciliação ----------


@dataclass(frozen=True)
class Divergence:
    warehouse_id: uuid.UUID
    variant_id: uuid.UUID
    on_hand: Decimal
    ledger: Decimal


async def reconcile(db: AsyncSession, tenant_id: uuid.UUID) -> list[Divergence]:
    """Compara o saldo projetado com a soma do ledger. Só aponta; não corrige."""
    ledger = (
        select(
            Movement.warehouse_id.label("warehouse_id"),
            MovementItem.variant_id.label("variant_id"),
            func.sum(MovementItem.quantity).label("total"),
        )
        .join(Movement, Movement.id == MovementItem.movement_id)
        .where(MovementItem.tenant_id == tenant_id)
        .group_by(Movement.warehouse_id, MovementItem.variant_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(
                func.coalesce(Balance.warehouse_id, ledger.c.warehouse_id),
                func.coalesce(Balance.variant_id, ledger.c.variant_id),
                func.coalesce(Balance.on_hand, ZERO),
                func.coalesce(ledger.c.total, ZERO),
            )
            .select_from(Balance)
            .join(
                ledger,
                (ledger.c.warehouse_id == Balance.warehouse_id)
                & (ledger.c.variant_id == Balance.variant_id),
                full=True,
            )
            .where(
                or_(Balance.tenant_id == tenant_id, Balance.tenant_id.is_(None)),
                func.coalesce(Balance.on_hand, ZERO) != func.coalesce(ledger.c.total, ZERO),
            )
        )
    ).all()
    return [Divergence(w, v, oh, total) for w, v, oh, total in rows]
