"""Regras de pedidos (ADR-0022).

- Rascunho: sem reserva; preço recalculado a cada leitura.
- Fechar: preço do backend, limites de desconto e custo, cópia dos itens, reserva do estoque.
- Confirmar: baixa a reserva (venda). Cancelar: libera a reserva ou estorna a venda.
- Prazo vencido: qualquer acesso cancela antes (determinístico); `expire_due` para o worker.

Toda escrita trava o pedido (`FOR UPDATE`) e faz commit aqui; erro antes do commit não grava
nada.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, delete, func, literal, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.automations import service as automations
from sysordem_api.catalog.listing import (
    decode_cursor,
    encode_cursor,
    like_pattern,
    variant_options,
)
from sysordem_api.catalog.models import Product, Variant
from sysordem_api.db import utcnow
from sysordem_api.fulfillment import hooks as fulfillment
from sysordem_api.orders import states
from sysordem_api.orders.models import Order, OrderEvent, OrderItem, OrderSettings
from sysordem_api.orders.schemas import (
    CancelIn,
    ConfirmIn,
    DeliveryIn,
    OrderAddressOut,
    OrderCreate,
    OrderCustomerOut,
    OrderDeliveryOut,
    OrderDiscountOut,
    OrderEventOut,
    OrderItemIn,
    OrderItemOut,
    OrderOut,
    OrderPage,
    OrderSettingsOut,
    OrderSettingsUpdate,
    OrderSummary,
    OrderUpdate,
    StatusIn,
)
from sysordem_api.parties.documents import mask_cpf
from sysordem_api.parties.models import Customer, CustomerAddress
from sysordem_api.payments import ledger as payments
from sysordem_api.pricing.schemas import QuoteIn, QuoteItemIn, QuoteOut, WholesaleStatus
from sysordem_api.pricing.service import PricingError, money, quote
from sysordem_api.stock import service as stock
from sysordem_api.tenants.permissions import Permission

ZERO = Decimal("0")
HUNDRED = Decimal("100")
DEFAULT_TEAM_DISCOUNT = Decimal("10.00")
DEFAULT_MINUTES_ONLINE = 30
DEFAULT_MINUTES_MANUAL = 24 * 60
ONLINE_CHANNELS = frozenset({"loja"})
EXPIRED_REASON = "Prazo de pagamento vencido"
# Ações que o sistema faz sozinho (vencimento), sem usuário.
SYSTEM = Actor(user_id=None, origin="worker")
SOURCE_TYPE = "pedido"

# Estados em que a anonimização do cliente espera (há endereço de entrega em uso).
IN_PROGRESS = frozenset(
    {"aguardando_pagamento", "confirmado", "em_separacao", "embalado", "despachado"}
)
AFTER_PAYMENT = frozenset({"confirmado", "em_separacao", "embalado", "despachado", "entregue"})


class OrderError(Exception):
    """Regra violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


def _constraint(e: IntegrityError) -> str | None:
    return getattr(getattr(e.orig, "diag", None), "constraint_name", None)


# ---------- configuração ----------


async def _settings(db: AsyncSession, tenant_id: uuid.UUID) -> OrderSettingsOut:
    row = await db.get(OrderSettings, tenant_id)
    if row is None:
        return OrderSettingsOut(
            team_discount_limit=DEFAULT_TEAM_DISCOUNT,
            pending_minutes_online=DEFAULT_MINUTES_ONLINE,
            pending_minutes_manual=DEFAULT_MINUTES_MANUAL,
        )
    return OrderSettingsOut(
        team_discount_limit=row.team_discount_limit,
        pending_minutes_online=row.pending_minutes_online,
        pending_minutes_manual=row.pending_minutes_manual,
    )


def _defaults(tenant_id: uuid.UUID) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id,
        "team_discount_limit": DEFAULT_TEAM_DISCOUNT,
        "pending_minutes_online": DEFAULT_MINUTES_ONLINE,
        "pending_minutes_manual": DEFAULT_MINUTES_MANUAL,
        "last_number": 0,
        "updated_at": utcnow(),
    }


async def get_settings(db: AsyncSession, tenant_id: uuid.UUID) -> OrderSettingsOut:
    return await _settings(db, tenant_id)


async def update_settings(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: OrderSettingsUpdate
) -> OrderSettingsOut:
    values = body.model_dump(exclude_unset=True, exclude_none=True)
    if values:
        await db.execute(
            pg_insert(OrderSettings)
            .values({**_defaults(tenant_id), **values})
            .on_conflict_do_update(
                index_elements=[OrderSettings.tenant_id],
                set_={**values, "updated_at": utcnow()},
            )
        )
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.PEDIDOS_CONFIG_ALTERADA,
            entity_type="configuracao_pedidos",
            entity_id=tenant_id,
            changes={k: str(v) for k, v in values.items()},
        )
        await db.commit()
    return await _settings(db, tenant_id)


async def _next_number(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Próximo número da empresa. A linha fica travada até o fim da transação: números em
    sequência, sem repetição (um pedido desfeito pode deixar um buraco, como em qualquer ERP)."""
    table = OrderSettings.__table__
    number = await db.scalar(
        pg_insert(OrderSettings)
        .values({**_defaults(tenant_id), "last_number": 1})
        .on_conflict_do_update(
            index_elements=[OrderSettings.tenant_id],
            set_={"last_number": table.c.last_number + 1},
        )
        .returning(OrderSettings.last_number)
    )
    if number is None:  # pragma: no cover - INSERT ... RETURNING sempre devolve a linha
        raise RuntimeError("numerador de pedidos sem retorno")
    return int(number)


# ---------- leitura de apoio ----------


@dataclass(frozen=True)
class _VariantInfo:
    sku: str
    product_name: str
    options: str
    unit: str
    price: Decimal
    cost: Decimal | None


async def _variant_info(
    db: AsyncSession, tenant_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, _VariantInfo]:
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(Variant.id, Variant.sku, Product.name, Product.unit, Variant.price, Variant.cost)
            .join(Product, Product.id == Variant.product_id)
            .where(Variant.tenant_id == tenant_id, Variant.id.in_(ids))
        )
    ).all()
    opts = await variant_options(db, tenant_id, ids)
    return {
        vid: _VariantInfo(
            sku=sku,
            product_name=name,
            options=" / ".join(o.value for o in opts.get(vid, [])),
            unit=unit,
            price=price,
            cost=cost,
        )
        for vid, sku, name, unit, price, cost in rows
    }


async def _items(db: AsyncSession, order_id: uuid.UUID) -> list[OrderItem]:
    return list(
        (
            await db.scalars(
                select(OrderItem).where(OrderItem.order_id == order_id).order_by(OrderItem.position)
            )
        ).all()
    )


async def _quote(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID | None,
    items: list[tuple[uuid.UUID, Decimal]],
) -> QuoteOut:
    try:
        return await quote(
            db,
            tenant_id,
            QuoteIn(
                items=[QuoteItemIn(variant_id=v, quantity=q) for v, q in items],
                customer_id=customer_id,
            ),
        )
    except PricingError as e:
        raise OrderError(e.code, e.details) from None


def _discount_amount(order: Order, subtotal: Decimal) -> Decimal:
    if order.discount_type is None or order.discount_value is None:
        return ZERO
    if order.discount_type == "percent":
        return money(subtotal * order.discount_value / HUNDRED)
    return order.discount_value


# ---------- cópias ----------


async def _set_customer(
    db: AsyncSession, tenant_id: uuid.UUID, order: Order, customer_id: uuid.UUID | None
) -> None:
    order.customer_id = customer_id
    if customer_id is None:
        order.customer_name = order.customer_kind = order.customer_document = None
        order.customer_phone = order.customer_email = None
        return
    c = await db.scalar(
        select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == customer_id,
            Customer.anonymized_at.is_(None),
        )
    )
    if c is None:
        raise OrderError("cliente_nao_encontrado")
    order.customer_name = c.name
    order.customer_kind = c.kind
    order.customer_document = c.document
    order.customer_phone = c.phone
    order.customer_email = c.email


async def _set_delivery(
    db: AsyncSession, tenant_id: uuid.UUID, order: Order, delivery: DeliveryIn
) -> None:
    order.delivery_method = delivery.method
    values: dict[str, Any] = dict.fromkeys(
        ("label", "zip_code", "street", "number", "complement", "district", "city", "state")
    )
    if delivery.address is not None:
        values.update(delivery.address.model_dump())
        values.pop("is_default", None)
    elif delivery.address_id is not None:
        if order.customer_id is None:
            raise OrderError("endereco_nao_encontrado")
        a = await db.scalar(
            select(CustomerAddress).where(
                CustomerAddress.tenant_id == tenant_id,
                CustomerAddress.customer_id == order.customer_id,
                CustomerAddress.id == delivery.address_id,
            )
        )
        if a is None:
            raise OrderError("endereco_nao_encontrado")
        values = {k: getattr(a, k) for k in values}
    for k, v in values.items():
        setattr(order, f"ship_{k}", v)


def _set_items(order: Order, tenant_id: uuid.UUID, items: list[OrderItemIn]) -> list[OrderItem]:
    return [
        OrderItem(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            order_id=order.id,
            position=pos,
            variant_id=i.variant_id,
            quantity=i.quantity,
        )
        for pos, i in enumerate(items)
    ]


# ---------- eventos ----------


def _event(
    db: AsyncSession,
    order: Order,
    to: str,
    user_id: uuid.UUID | None,
    reason: str | None = None,
) -> None:
    db.add(
        OrderEvent(
            id=uuid.uuid4(),
            tenant_id=order.tenant_id,
            order_id=order.id,
            from_status=None if to == "rascunho" else order.status,
            to_status=to,
            reason=reason,
            created_by=user_id,
            created_at=utcnow(),
        )
    )
    order.status = to
    order.updated_at = utcnow()


def _audit(
    db: AsyncSession,
    order: Order,
    actor: Actor,
    action: AuditAction,
    changes: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    record(
        db,
        tenant_id=order.tenant_id,
        actor=actor,
        action=action,
        entity_type="pedido",
        entity_id=order.id,
        changes={"numero": order.number, **(changes or {})},
        reason=reason,
    )


# ---------- vencimento ----------


async def _expire(db: AsyncSession, order: Order, now: datetime) -> bool:
    """Cancela pelo sistema o pedido (já travado) que passou do prazo de pagamento."""
    if order.status != "aguardando_pagamento" or order.expires_at is None:
        return False
    if order.expires_at > now:
        return False
    if order.reservation_id is not None:
        await stock.release(db, order.tenant_id, order.reservation_id)
    _event(db, order, "cancelado", None, EXPIRED_REASON)
    await payments.order_cancelled(db, order.tenant_id, order.id, expired=True, actor=SYSTEM)
    return True


async def expire_due(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Cancela os pedidos vencidos da empresa. Para o worker e para as leituras; não faz
    commit. Pula os travados por outra transação (ela mesma aplica o vencimento)."""
    now = utcnow()
    due = (
        await db.scalars(
            select(Order)
            .where(
                Order.tenant_id == tenant_id,
                Order.status == "aguardando_pagamento",
                Order.expires_at <= now,
            )
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
    ).all()
    for order in due:
        await _expire(db, order, now)
    await db.flush()
    return len(due)


async def _lock(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    order = await db.scalar(
        select(Order)
        .where(Order.tenant_id == tenant_id, Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise OrderError("pedido_nao_encontrado")
    return order


async def lock_fresh(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    """Trava e aplica o vencimento. Se venceu, grava o cancelamento já (sobrevive ao erro que
    a ação devolver em seguida) e devolve o pedido travado de novo."""
    order = await _lock(db, tenant_id, order_id)
    if await _expire(db, order, utcnow()):
        await db.commit()
        order = await _lock(db, tenant_id, order_id)
    return order


# ---------- fechamento ----------


async def _close(
    db: AsyncSession,
    order: Order,
    actor: Actor,
    permissions: frozenset[Permission],
    pending_minutes: int | None = None,
) -> None:
    """`rascunho → aguardando_pagamento`, na transação de quem chama. `pending_minutes` troca o
    prazo do canal (a loja usa o dos manuais quando o pagamento é combinado, ADR-0045)."""
    tenant_id = order.tenant_id
    items = await _items(db, order.id)
    if order.customer_id is not None:  # a cópia do cliente é refeita ao fechar
        await _set_customer(db, tenant_id, order, order.customer_id)
    if order.delivery_method == "entrega" and order.ship_zip_code is None:
        raise OrderError("endereco_nao_encontrado")
    q = await _quote(db, tenant_id, order.customer_id, [(i.variant_id, i.quantity) for i in items])
    info = await _variant_info(db, tenant_id, [i.variant_id for i in items])

    discount = _discount_amount(order, q.subtotal)
    if discount > q.subtotal:
        raise OrderError("desconto_maior_que_subtotal")
    settings = await _settings(db, tenant_id)
    if discount > ZERO and Permission.PEDIDOS_DESCONTO not in permissions:
        pct = discount * HUNDRED / q.subtotal if q.subtotal > ZERO else HUNDRED
        if pct > settings.team_discount_limit:
            raise OrderError(
                "desconto_acima_do_limite", {"limit": str(settings.team_discount_limit)}
            )
    cost = ZERO
    for i in items:
        unit_cost = info[i.variant_id].cost
        if unit_cost is not None:  # sem custo cadastrado não entra na conta
            cost += unit_cost * i.quantity
    if q.subtotal - discount < cost and Permission.PEDIDOS_ABAIXO_CUSTO not in permissions:
        raise OrderError("abaixo_do_custo")

    minutes = pending_minutes or (
        settings.pending_minutes_online
        if order.channel in ONLINE_CHANNELS
        else settings.pending_minutes_manual
    )
    try:
        reservation = await stock.reserve(
            db,
            tenant_id,
            source_type=SOURCE_TYPE,
            source_id=order.id,
            items={i.variant_id: i.quantity for i in items},
            actor=actor,
            ttl=timedelta(minutes=minutes),
        )
    except stock.StockError as e:
        raise OrderError(e.code, e.details) from None

    lines = {line.variant_id: line for line in q.items}
    for item in items:
        line, vi = lines[item.variant_id], info[item.variant_id]
        item.sku = vi.sku
        item.product_name = vi.product_name
        item.options = vi.options
        item.unit = vi.unit
        item.base_price = line.base_price
        item.unit_price = line.unit_price
        item.rule = line.rule
        item.price_list_id = line.price_list_id
        item.total = line.total
        item.unit_cost = vi.cost
    order.subtotal = q.subtotal
    order.discount_amount = discount if order.discount_type is not None else None
    order.total = q.subtotal - discount + order.shipping_amount
    order.wholesale = q.wholesale.model_dump(mode="json")
    order.reservation_id = reservation.id
    order.expires_at = reservation.expires_at
    _event(db, order, "aguardando_pagamento", actor.user_id)
    _audit(db, order, actor, AuditAction.PEDIDO_FECHADO, {"total": str(order.total)})
    await automations.emit_order(db, order, "pedido.novo")  # aviso ao n8n (ADR-0036)


# ---------- saída ----------


def _customer_out(order: Order, show_document: bool) -> OrderCustomerOut | None:
    if order.customer_name is None:
        return None
    document, masked = order.customer_document, False
    if document is not None and order.customer_kind == "pf" and not show_document:
        document, masked = mask_cpf(document), True
    return OrderCustomerOut(
        id=order.customer_id,
        name=order.customer_name,
        document=document,
        document_masked=masked,
        phone=order.customer_phone,
        email=order.customer_email,
    )


def _delivery_out(order: Order) -> OrderDeliveryOut:
    address = None
    if order.ship_zip_code is not None:
        address = OrderAddressOut(
            label=order.ship_label,
            zip_code=order.ship_zip_code,
            street=order.ship_street or "",
            number=order.ship_number or "",
            complement=order.ship_complement,
            district=order.ship_district or "",
            city=order.ship_city or "",
            state=order.ship_state,  # type: ignore[arg-type]
        )
    return OrderDeliveryOut(method=order.delivery_method, address=address)  # type: ignore[arg-type]


async def _live_lines(
    db: AsyncSession, order: Order, items: list[OrderItem]
) -> tuple[list[OrderItemOut], Decimal, WholesaleStatus | None]:
    """Preços de hoje para o rascunho. Se o cálculo não fecha (variante desligada, cliente
    anonimizado), mostra o varejo do catálogo: fechar é que recusa, com o motivo."""
    tenant_id = order.tenant_id
    info = await _variant_info(db, tenant_id, [i.variant_id for i in items])
    try:
        q: QuoteOut | None = await _quote(
            db, tenant_id, order.customer_id, [(i.variant_id, i.quantity) for i in items]
        )
    except OrderError:
        q = None
    lines = {line.variant_id: line for line in q.items} if q else {}
    out: list[OrderItemOut] = []
    subtotal = ZERO
    for i in items:
        vi = info[i.variant_id]
        line = lines.get(i.variant_id)
        unit_price = line.unit_price if line else vi.price
        total = line.total if line else money(vi.price * i.quantity)
        subtotal += total
        out.append(
            OrderItemOut(
                variant_id=i.variant_id,
                sku=vi.sku,
                product_name=vi.product_name,
                options=vi.options,
                unit=vi.unit,  # type: ignore[arg-type]
                quantity=i.quantity,
                base_price=vi.price,
                unit_price=unit_price,
                rule=line.rule if line else "varejo",
                price_list_id=line.price_list_id if line else None,
                total=total,
            )
        )
    return out, subtotal, q.wholesale if q else None


def _locked_lines(items: list[OrderItem]) -> list[OrderItemOut]:
    return [
        OrderItemOut(
            variant_id=i.variant_id,
            sku=i.sku or "",
            product_name=i.product_name or "",
            options=i.options or "",
            unit=i.unit,  # type: ignore[arg-type]
            quantity=i.quantity,
            base_price=i.base_price,  # type: ignore[arg-type]
            unit_price=i.unit_price,  # type: ignore[arg-type]
            rule=i.rule,  # type: ignore[arg-type]
            price_list_id=i.price_list_id,
            total=i.total,  # type: ignore[arg-type]
        )
        for i in items
    ]


async def _out(db: AsyncSession, order: Order, show_document: bool) -> OrderOut:
    items = await _items(db, order.id)
    locked = order.subtotal is not None
    wholesale: WholesaleStatus | None
    if locked:
        lines = _locked_lines(items)
        subtotal = order.subtotal or ZERO
        discount = order.discount_amount or ZERO
        total = order.total or ZERO
        wholesale = WholesaleStatus.model_validate(order.wholesale) if order.wholesale else None
    else:
        lines, subtotal, wholesale = await _live_lines(db, order, items)
        discount = min(_discount_amount(order, subtotal), subtotal)
        total = subtotal - discount + order.shipping_amount
    events = (
        await db.scalars(
            select(OrderEvent)
            .where(OrderEvent.order_id == order.id)
            .order_by(OrderEvent.created_at, OrderEvent.id)
        )
    ).all()
    return OrderOut(
        id=order.id,
        number=order.number,
        status=order.status,  # type: ignore[arg-type]
        channel=order.channel,  # type: ignore[arg-type]
        prices_locked=locked,
        customer=_customer_out(order, show_document),
        delivery=_delivery_out(order),
        items=lines,
        subtotal=subtotal,
        discount=(
            OrderDiscountOut(
                type=order.discount_type,  # type: ignore[arg-type]
                value=order.discount_value or ZERO,
                amount=discount,
            )
            if order.discount_type is not None
            else None
        ),
        shipping_amount=order.shipping_amount,
        total=total,
        wholesale=wholesale,
        payment_method=order.payment_method,  # type: ignore[arg-type]
        notes=order.notes,
        expires_at=order.expires_at if order.status == "aguardando_pagamento" else None,
        history=[
            OrderEventOut(
                from_status=e.from_status,  # type: ignore[arg-type]
                to_status=e.to_status,  # type: ignore[arg-type]
                at=e.created_at,
                by=e.created_by,
                reason=e.reason,
            )
            for e in events
        ],
        created_by=order.created_by,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


# ---------- leitura ----------


async def order_out(db: AsyncSession, order: Order, show_document: bool) -> OrderOut:
    return await _out(db, order, show_document)


async def get_order(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, *, show_document: bool
) -> OrderOut:
    if await expire_due(db, tenant_id):
        await db.commit()
    order = await db.scalar(select(Order).where(Order.tenant_id == tenant_id, Order.id == order_id))
    if order is None:
        raise OrderError("pedido_nao_encontrado")
    return await _out(db, order, show_document)


async def list_orders(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    status: str | None,
    channel: str | None,
    customer_id: uuid.UUID | None,
    q: str | None,
    limit: int,
    cursor: str | None,
) -> OrderPage:
    if await expire_due(db, tenant_id):
        await db.commit()
    count = (
        select(func.count())
        .where(OrderItem.order_id == Order.id)
        .correlate(Order)
        .scalar_subquery()
    )
    query = select(Order, count).where(Order.tenant_id == tenant_id)
    if status is not None:
        query = query.where(Order.status == status)
    if channel is not None:
        query = query.where(Order.channel == channel)
    if customer_id is not None:
        query = query.where(Order.customer_id == customer_id)
    term = (q or "").strip().lstrip("#")
    if term:
        conds: list[ColumnElement[bool]] = [Order.customer_name.ilike(like_pattern(term))]
        if term.isdigit() and len(term) <= 9:
            conds.append(Order.number == int(term))
        query = query.where(or_(*conds))
    if cursor is not None:
        values = decode_cursor(cursor, 2)
        try:
            after = (datetime.fromisoformat(values[0]), uuid.UUID(values[1]))  # type: ignore[index]
        except (TypeError, ValueError):
            raise OrderError("cursor_invalido") from None
        query = query.where(
            tuple_(Order.created_at, Order.id) < tuple_(literal(after[0]), literal(after[1]))
        )
    rows = (
        await db.execute(query.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit + 1))
    ).all()
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1][0]
        next_cursor = encode_cursor([last.created_at.isoformat(), str(last.id)])
    return OrderPage(
        items=[
            OrderSummary(
                id=o.id,
                number=o.number,
                status=o.status,
                channel=o.channel,
                customer_name=o.customer_name,
                item_count=n,
                total=o.total,
                expires_at=o.expires_at if o.status == "aguardando_pagamento" else None,
                created_at=o.created_at,
            )
            for o, n in page
        ],
        next_cursor=next_cursor,
    )


# ---------- escrita ----------


def request_hash(body: OrderCreate) -> str:
    raw = json.dumps(body.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


async def _replay(db: AsyncSession, tenant_id: uuid.UUID, key: str, body_hash: str) -> Order | None:
    found = await db.scalar(
        select(Order).where(Order.tenant_id == tenant_id, Order.idempotency_key == key)
    )
    if found is not None and found.request_hash != body_hash:
        raise OrderError("chave_idempotencia_reutilizada")
    return found


async def _insert(
    db: AsyncSession,
    order: Order,
    actor: Actor,
    permissions: frozenset[Permission],
    body: OrderCreate,
) -> None:
    order.number = await _next_number(db, order.tenant_id)
    db.add(order)
    await db.flush()  # o pedido antes do histórico e dos itens (FKs sem relationship)
    _event(db, order, "rascunho", actor.user_id)
    db.add_all(_set_items(order, order.tenant_id, body.items))
    await db.flush()
    _audit(db, order, actor, AuditAction.PEDIDO_CRIADO, {"canal": order.channel})
    if body.close:
        await _close(db, order, actor, permissions)


async def build_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    permissions: frozenset[Permission],
    body: OrderCreate,
    idempotency_key: str,
    body_hash: str,
) -> Order:
    """Cria o pedido (e fecha, se `body.close`) na transação de quem chama, sem commit.
    Usado pela rota de pedidos e pela venda do PDV (ADR-0035)."""
    now = utcnow()
    order = Order(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        number=0,
        status="rascunho",
        channel=body.channel,
        delivery_method=body.delivery.method,
        discount_type=body.discount.type if body.discount else None,
        discount_value=money(body.discount.value) if body.discount else None,
        shipping_amount=money(body.shipping_amount),  # como volta do banco: "0.00"
        notes=body.notes,
        idempotency_key=idempotency_key,
        request_hash=body_hash,
        created_by=actor.user_id,
        created_at=now,
        updated_at=now,
    )
    await _set_customer(db, tenant_id, order, body.customer_id)
    await _set_delivery(db, tenant_id, order, body.delivery)
    # Valida variantes, unidade e cliente antes de gastar um número.
    await _quote(db, tenant_id, body.customer_id, [(i.variant_id, i.quantity) for i in body.items])
    await _insert(db, order, actor, permissions, body)
    return order


@dataclass(frozen=True)
class StoreBuyer:
    """O que a pessoa digitou na loja; vira só a cópia no pedido (sem ligar ao cadastro)."""

    name: str
    phone: str
    email: str | None
    cpf: str | None


async def build_store_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    *,
    items: list[tuple[uuid.UUID, int]],
    buyer: StoreBuyer,
    delivery_method: str,
    delivery_label: str | None,
    address: dict[str, Any] | None,
    shipping_amount: Decimal,
    notes: str | None,
    pending_minutes: int,
    idempotency_key: str,
    body_hash: str,
    public_token_hash: str,
) -> Order:
    """Pedido do canal `loja`, já fechado, na transação de quem chama (WEB-002, ADR-0045).

    Sem cliente do cadastro: o preço é o de varejo/atacado de qualquer pessoa. Sem desconto; a
    regra "abaixo do custo" não se aplica porque o preço é o que a loja publicou.
    """
    now = utcnow()
    order = Order(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        number=await _next_number(db, tenant_id),
        status="rascunho",
        channel="loja",
        customer_id=None,
        customer_name=buyer.name,
        customer_kind="pf" if buyer.cpf else None,
        customer_document=buyer.cpf,
        customer_phone=buyer.phone,
        customer_email=buyer.email,
        delivery_method=delivery_method,
        discount_type=None,
        discount_value=None,
        shipping_amount=money(shipping_amount),
        notes=notes,
        idempotency_key=idempotency_key,
        request_hash=body_hash,
        public_token_hash=public_token_hash,
        created_by=actor.user_id,
        created_at=now,
        updated_at=now,
    )
    for k in ("zip_code", "street", "number", "complement", "district", "city", "state"):
        setattr(order, f"ship_{k}", (address or {}).get(k))
    order.ship_label = delivery_label[:30] if delivery_label else None
    db.add(order)
    await db.flush()
    _event(db, order, "rascunho", actor.user_id)
    lines = [OrderItemIn(variant_id=v, quantity=Decimal(q)) for v, q in items]
    db.add_all(_set_items(order, tenant_id, lines))
    await db.flush()
    _audit(db, order, actor, AuditAction.PEDIDO_CRIADO, {"canal": "loja"})
    await _close(db, order, actor, frozenset({Permission.PEDIDOS_ABAIXO_CUSTO}), pending_minutes)
    return order


async def replay(db: AsyncSession, tenant_id: uuid.UUID, key: str, body_hash: str) -> Order | None:
    """O pedido já criado com esta chave (mesmo corpo), ou `None`. Outro corpo: erro."""
    return await _replay(db, tenant_id, key, body_hash)


def is_idempotency_race(e: IntegrityError) -> bool:
    return _constraint(e) == "uq_orders_idempotencia"


async def create_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    permissions: frozenset[Permission],
    body: OrderCreate,
    idempotency_key: str,
) -> tuple[OrderOut, bool]:
    """Devolve o pedido e se ele foi criado agora (`False` = reenvio da mesma chave)."""
    show = Permission.CLIENTES_DOCUMENTO in permissions
    body_hash = request_hash(body)
    existing = await _replay(db, tenant_id, idempotency_key, body_hash)
    if existing is not None:
        return await _out(db, existing, show), False

    try:
        order = await build_order(
            db, tenant_id, actor, permissions, body, idempotency_key, body_hash
        )
        await db.commit()
    except IntegrityError as e:
        # Mesma chave enviada duas vezes ao mesmo tempo: o segundo espera o primeiro no índice
        # único (no flush ou no commit) e devolve o pedido dele.
        await db.rollback()
        if _constraint(e) != "uq_orders_idempotencia":
            raise
        existing = await _replay(db, tenant_id, idempotency_key, body_hash)
        if existing is None:  # a outra transação que usou a chave foi desfeita
            raise
        return await _out(db, existing, show), False
    return await _out(db, order, show), True


async def update_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    body: OrderUpdate,
    *,
    show_document: bool,
) -> OrderOut:
    order = await lock_fresh(db, tenant_id, order_id)
    if order.status != "rascunho":
        raise OrderError("pedido_fechado")
    fields = body.model_fields_set
    if "customer_id" in fields:
        await _set_customer(db, tenant_id, order, body.customer_id)
    if "delivery" in fields and body.delivery is not None:
        await _set_delivery(db, tenant_id, order, body.delivery)
    if "discount" in fields:
        order.discount_type = body.discount.type if body.discount else None
        order.discount_value = money(body.discount.value) if body.discount else None
    if "shipping_amount" in fields and body.shipping_amount is not None:
        order.shipping_amount = money(body.shipping_amount)
    if "notes" in fields:
        order.notes = body.notes
    if "items" in fields and body.items is not None:
        await db.execute(delete(OrderItem).where(OrderItem.order_id == order.id))
        db.add_all(_set_items(order, tenant_id, body.items))
        await db.flush()
    items = await _items(db, order.id)
    await _quote(db, tenant_id, order.customer_id, [(i.variant_id, i.quantity) for i in items])
    order.updated_at = utcnow()
    if fields:
        _audit(db, order, actor, AuditAction.PEDIDO_ALTERADO, {"campos": sorted(fields)})
    await db.commit()
    return await _out(db, order, show_document)


async def close_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    permissions: frozenset[Permission],
    order_id: uuid.UUID,
) -> OrderOut:
    order = await lock_fresh(db, tenant_id, order_id)
    if order.status == "rascunho":
        await _close(db, order, actor, permissions)
        await db.commit()
    elif order.status != "aguardando_pagamento":
        raise OrderError("pedido_fechado")
    return await _out(db, order, Permission.CLIENTES_DOCUMENTO in permissions)


async def confirm_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    body: ConfirmIn,
    *,
    show_document: bool,
) -> OrderOut:
    order = await _lock(db, tenant_id, order_id)
    if await _expire(db, order, utcnow()):
        await db.commit()  # o cancelamento pelo sistema fica, mesmo com o erro
        raise OrderError("pedido_vencido")
    if order.status in AFTER_PAYMENT:
        return await _out(db, order, show_document)
    await confirm_locked(db, order, actor, body.payment_method, body.note)
    await db.commit()
    return await _out(db, order, show_document)


async def confirm_locked(
    db: AsyncSession, order: Order, actor: Actor, payment_method: str, note: str | None
) -> None:
    """Confirma o pedido já travado e em dia (venda no estoque, evento, auditoria). Sem
    commit. Usado à mão (rota) e pelo Pix conferido no provedor (webhook)."""
    if order.status not in states.CONFIRM or order.reservation_id is None:
        raise OrderError("transicao_invalida", {"status": order.status})
    try:
        await stock.confirm(db, order.tenant_id, order.reservation_id, actor=actor)
    except stock.StockError as e:
        raise OrderError(e.code, e.details) from None
    order.payment_method = payment_method
    order.payment_note = note
    _event(db, order, states.CONFIRM[order.status], actor.user_id)
    _audit(db, order, actor, AuditAction.PEDIDO_CONFIRMADO, {"forma_pagamento": payment_method})
    await fulfillment.order_confirmed(db, order)  # tarefa de separação (ADR-0030)
    await automations.emit_order(db, order, "pagamento.confirmado")  # aviso ao n8n


async def cancel_unpaid_by_system(
    db: AsyncSession, order: Order, actor: Actor, reason: str
) -> None:
    """Cancela pelo sistema um pedido travado que ainda aguarda pagamento (ex.: Pix pago sem
    estoque para confirmar). Sem commit."""
    if order.status != "aguardando_pagamento":
        return
    if order.reservation_id is not None:
        await stock.release(db, order.tenant_id, order.reservation_id)
    _event(db, order, "cancelado", None, reason)
    _audit(db, order, actor, AuditAction.PEDIDO_CANCELADO, {"de": "aguardando_pagamento"}, reason)
    await payments.order_cancelled(db, order.tenant_id, order.id, expired=False, actor=actor)


async def advance_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    body: StatusIn,
    *,
    show_document: bool,
) -> OrderOut:
    order = await lock_fresh(db, tenant_id, order_id)
    if order.status != body.to:
        if body.to in ("em_separacao", "embalado") and await fulfillment.has_open_task(
            db, tenant_id, order_id
        ):
            raise OrderError("use_a_expedicao")
        if body.to in ("despachado", "entregue") and await fulfillment.is_packed(
            db, tenant_id, order_id
        ):
            raise OrderError("use_a_expedicao")  # romaneio ou código de retirada (ADR-0031)
        await advance_locked(db, order, body.to, actor)
        await db.commit()
    return await _out(db, order, show_document)


async def advance_locked(db: AsyncSession, order: Order, to: str, actor: Actor) -> None:
    """Avança o pedido já travado (rota manual e expedição). Sem commit. Entregue direto
    (retirada no balcão) cancela a tarefa de separação aberta."""
    if not states.can_advance(order.status, to, order.delivery_method):
        raise OrderError("transicao_invalida", {"status": order.status})
    before = order.status
    _event(db, order, to, actor.user_id)
    _audit(db, order, actor, AuditAction.PEDIDO_AVANCADO, {"de": before, "para": to})
    if to == "entregue":
        await fulfillment.close_without_packing(db, order.tenant_id, order.id)


async def cancel_order(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    body: CancelIn,
    *,
    show_document: bool,
) -> OrderOut:
    order = await lock_fresh(db, tenant_id, order_id)
    if order.status != "cancelado":
        await cancel_locked(db, order, actor, body.reason)
        await db.commit()
    return await _out(db, order, show_document)


async def cancel_pos_sale_locked(db: AsyncSession, order: Order, actor: Actor, reason: str) -> None:
    """Cancela a venda do PDV já entregue (exceção do ADR-0035 ao ADR-0022: só com o caixa
    da venda aberto, conferido por quem chama). Estorna a venda no estoque. Sem commit."""
    if order.status != "entregue" or order.reservation_id is None:
        raise OrderError("transicao_invalida", {"status": order.status})
    try:
        await stock.reverse_sale(
            db, order.tenant_id, order.reservation_id, reason=reason, actor=actor
        )
    except stock.StockError as e:
        raise OrderError(e.code, e.details) from None
    _event(db, order, "cancelado", actor.user_id, reason)
    _audit(db, order, actor, AuditAction.PEDIDO_CANCELADO, {"de": "entregue", "pdv": True}, reason)


async def cancel_locked(db: AsyncSession, order: Order, actor: Actor, reason: str) -> None:
    """Cancela o pedido já travado (rota e decisão de falta na expedição). Sem commit."""
    if not states.can_cancel(order.status):
        raise OrderError("transicao_invalida", {"status": order.status})
    before = order.status
    tenant_id = order.tenant_id
    if order.reservation_id is not None:
        if before in states.CANCEL_BEFORE_SALE:
            await stock.release(db, tenant_id, order.reservation_id)
        else:
            await stock.reverse_sale(
                db, tenant_id, order.reservation_id, reason=reason, actor=actor
            )
    _event(db, order, "cancelado", actor.user_id, reason)
    _audit(db, order, actor, AuditAction.PEDIDO_CANCELADO, {"de": before}, reason)
    await payments.order_cancelled(db, tenant_id, order.id, expired=False, actor=actor)
    await fulfillment.close_without_packing(db, tenant_id, order.id)
