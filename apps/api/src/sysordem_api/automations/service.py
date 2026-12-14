"""Automações (AUT-001, ADR-0036).

- A API grava o evento na caixa de saída, na transação da mudança que o gerou.
- O worker entrega assinado (HMAC-SHA256 sobre "timestamp.corpo") no endereço do n8n da
  plataforma, tenta de novo com espera crescente e desiste depois de 24 horas.
- O worker também procura estoque baixo (só avisa quando a variante cruza o limite) e
  monta o resumo do dia na hora escolhida pela empresa.

Nenhum evento leva nome, documento, telefone ou endereço de cliente.
"""

import hashlib
import hmac
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

import httpx2 as httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.automations.models import AutomationEvent, AutomationSettings, LowStockMark
from sysordem_api.automations.schemas import (
    ALL_EVENTS,
    DEFAULT_LOW_STOCK,
    DEFAULT_SUMMARY_HOUR,
    AutomationEventOut,
    AutomationEventPage,
    AutomationSettingsOut,
    AutomationSettingsUpdate,
)
from sysordem_api.catalog.listing import decode_cursor, encode_cursor, variant_options
from sysordem_api.catalog.models import Product, Variant
from sysordem_api.db import utcnow
from sysordem_api.orders.models import Order, OrderEvent, OrderItem
from sysordem_api.pos.models import PosSale
from sysordem_api.stock.models import Balance, Reservation, ReservationItem
from sysordem_api.tenants.models import Tenant

log = logging.getLogger(__name__)

# Horário de Brasília sem horário de verão (extinto em 2019). Offset fixo: não depende do
# banco de fusos do sistema, que a imagem do contêiner pode não ter.
BRASILIA = timezone(timedelta(hours=-3), "BRT")
GIVE_UP_AFTER = timedelta(hours=24)
MAX_WAIT = timedelta(hours=1)
KEEP_DELIVERED = timedelta(days=30)
BATCH = 100
LOW_STOCK_PER_ROUND = 50
TIMEOUT_S = 10.0
SIGNATURE_HEADER = "X-Ordem-Assinatura"


class AutomationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------- funções puras ----------


def wait_after(attempts: int) -> timedelta:
    """Espera antes da próxima tentativa: 1, 2, 4, 8… minutos, no máximo 1 hora."""
    return min(timedelta(minutes=2 ** max(attempts - 1, 0)), MAX_WAIT)


def body_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def sign(secret: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def local_day(now: datetime) -> tuple[date, datetime, datetime]:
    """Data de hoje em Brasília e o intervalo [meia-noite, agora) em UTC."""
    local = now.astimezone(BRASILIA)
    start = datetime.combine(local.date(), time(0), tzinfo=BRASILIA)
    return local.date(), start.astimezone(UTC), now


def summary_due(cfg: AutomationSettings, now: datetime) -> bool:
    local = now.astimezone(BRASILIA)
    return (
        cfg.enabled
        and "resumo.diario" in cfg.events
        and local.hour >= cfg.daily_summary_hour
        and cfg.last_summary_on != local.date()
    )


def _money(v: Decimal | None) -> str:
    return str((v or Decimal(0)).quantize(Decimal("0.01")))


def _qty(v: Decimal) -> str:
    """Quantidade sem zeros sobrando: 10.000 vira "10" e 1.500 vira "1.5"."""
    return str(int(v)) if v == v.to_integral() else str(v.normalize())


# ---------- configuração ----------


def _out(row: AutomationSettings | None, platform_ready: bool) -> AutomationSettingsOut:
    if row is None:
        return AutomationSettingsOut(
            enabled=False,
            events=list(ALL_EVENTS),
            notify_email=None,
            low_stock_threshold=DEFAULT_LOW_STOCK,
            daily_summary_hour=DEFAULT_SUMMARY_HOUR,
            platform_ready=platform_ready,
            updated_at=None,
            updated_by=None,
        )
    return AutomationSettingsOut(
        enabled=row.enabled,
        events=[e for e in ALL_EVENTS if e in row.events],
        notify_email=row.notify_email,
        low_stock_threshold=row.low_stock_threshold,
        daily_summary_hour=row.daily_summary_hour,
        platform_ready=platform_ready,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


async def get_settings(
    db: AsyncSession, tenant_id: uuid.UUID, platform_ready: bool
) -> AutomationSettingsOut:
    row = await db.get(AutomationSettings, tenant_id, populate_existing=True)
    return _out(row, platform_ready)


async def update_settings(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    body: AutomationSettingsUpdate,
    platform_ready: bool,
) -> AutomationSettingsOut:
    row = await db.get(AutomationSettings, tenant_id, with_for_update=True)
    before = _out(row, platform_ready).model_dump(
        mode="json", exclude={"updated_at", "updated_by", "platform_ready"}
    )
    if row is None:
        row = AutomationSettings(tenant_id=tenant_id)
        db.add(row)
    row.enabled = body.enabled
    row.events = [e for e in ALL_EVENTS if e in body.events]
    row.notify_email = str(body.notify_email).lower() if body.notify_email else None
    row.low_stock_threshold = body.low_stock_threshold
    row.daily_summary_hour = body.daily_summary_hour
    row.updated_at = utcnow()
    row.updated_by = actor.user_id
    after = _out(row, platform_ready).model_dump(
        mode="json", exclude={"updated_at", "updated_by", "platform_ready"}
    )
    if before != after:
        # O e-mail não vai para a auditoria: registra só que mudou.
        changed = {k: after[k] for k in after if k != "notify_email" and before[k] != after[k]}
        if before["notify_email"] != after["notify_email"]:
            changed["email_alterado"] = True
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.AUTOMACOES_ALTERADAS,
            entity_type="automation_settings",
            entity_id=tenant_id,
            changes=changed,
        )
    await db.commit()
    return _out(row, platform_ready)


# ---------- caixa de saída ----------


async def _active(db: AsyncSession, tenant_id: uuid.UUID, type_: str) -> AutomationSettings | None:
    cfg = await db.get(AutomationSettings, tenant_id)
    if cfg is None or not cfg.enabled or type_ not in cfg.events:
        return None
    return cfg


async def _enqueue(
    db: AsyncSession,
    cfg: AutomationSettings,
    type_: str,
    data: dict[str, Any],
    now: datetime | None = None,
) -> AutomationEvent:
    now = now or utcnow()
    tenant = await db.get(Tenant, cfg.tenant_id)
    event_id = uuid.uuid4()
    payload = {
        "id": str(event_id),
        "type": type_,
        "occurred_at": now.isoformat(),
        "tenant": {"id": str(cfg.tenant_id), "name": tenant.name if tenant else None},
        "notify_email": cfg.notify_email,
        "data": data,
    }
    event = AutomationEvent(
        id=event_id,
        tenant_id=cfg.tenant_id,
        type=type_,
        payload=payload,
        status="pendente",
        attempts=0,
        created_at=now,
        next_attempt_at=now,
    )
    db.add(event)
    await db.flush()
    return event


async def emit_order(db: AsyncSession, order: Order, type_: str) -> None:
    """`pedido.novo` ou `pagamento.confirmado`, na transação de quem chama."""
    cfg = await _active(db, order.tenant_id, type_)
    if cfg is None:
        return
    items = await db.scalar(
        select(func.coalesce(func.sum(OrderItem.quantity), 0)).where(OrderItem.order_id == order.id)
    )
    data: dict[str, Any] = {
        "order_id": str(order.id),
        "number": order.number,
        "channel": order.channel,
        "total": _money(order.total),
        "items": _qty(Decimal(items or 0)),
    }
    if type_ == "pagamento.confirmado":
        data["payment_method"] = order.payment_method
    await _enqueue(db, cfg, type_, data)


def _event_out(e: AutomationEvent) -> AutomationEventOut:
    return AutomationEventOut(
        id=e.id,
        type=e.type,  # type: ignore[arg-type]
        status=e.status,  # type: ignore[arg-type]
        attempts=e.attempts,
        last_error=e.last_error,
        created_at=e.created_at,
        delivered_at=e.delivered_at,
        next_attempt_at=e.next_attempt_at,
    )


async def send_test(
    db: AsyncSession, tenant_id: uuid.UUID, platform_ready: bool
) -> AutomationEventOut:
    if not platform_ready:
        raise AutomationError("automacao_indisponivel")
    cfg = await db.get(AutomationSettings, tenant_id)
    if cfg is None or not cfg.enabled:
        raise AutomationError("automacao_desligada")
    event = await _enqueue(db, cfg, "teste", {"message": "Evento de teste do Ordem+"})
    await db.commit()
    return _event_out(event)


async def list_events(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    status: str | None,
    cursor: str | None,
    limit: int,
) -> AutomationEventPage:
    stmt = select(AutomationEvent).where(AutomationEvent.tenant_id == tenant_id)
    if status is not None:
        stmt = stmt.where(AutomationEvent.status == status)
    if cursor is not None:
        values = decode_cursor(cursor, 1)
        if values is None or not isinstance(values[0], int):
            raise AutomationError("cursor_invalido")
        stmt = stmt.where(AutomationEvent.seq < values[0])
    rows = (await db.scalars(stmt.order_by(AutomationEvent.seq.desc()).limit(limit + 1))).all()
    page = rows[:limit]
    next_cursor = encode_cursor([page[-1].seq]) if len(rows) > limit else None
    return AutomationEventPage(items=[_event_out(e) for e in page], next_cursor=next_cursor)


# ---------- worker ----------


@dataclass(frozen=True)
class Platform:
    """Endereço e segredo do n8n da plataforma. Sem eles, nada é entregue."""

    url: str | None
    secret: str | None

    @property
    def ready(self) -> bool:
        return bool(self.url and self.secret)


@dataclass
class DeliveryResult:
    delivered: int = 0
    retried: int = 0
    failed: int = 0


async def _post(http: httpx.AsyncClient, platform: Platform, e: AutomationEvent) -> str | None:
    """Entrega um evento. Devolve `None` se entregue, ou o resumo do erro (sem dados)."""
    if platform.url is None or platform.secret is None:
        return "n8n não configurado na plataforma"
    body = body_bytes(e.payload)
    timestamp = int(utcnow().timestamp())
    headers = {
        "Content-Type": "application/json",
        "X-Ordem-Evento": e.type,
        "X-Ordem-Id": str(e.id),
        "X-Ordem-Timestamp": str(timestamp),
        SIGNATURE_HEADER: sign(platform.secret, timestamp, body),
    }
    try:
        r = await http.post(platform.url, content=body, headers=headers, timeout=TIMEOUT_S)
    except httpx.TimeoutException:
        return "sem resposta"
    except httpx.HTTPError as err:
        return f"falha de conexão ({type(err).__name__})"[:60]
    if 200 <= r.status_code < 300:
        return None
    return f"HTTP {r.status_code}"


async def deliver_due(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    http: httpx.AsyncClient,
    platform: Platform,
    now: datetime | None = None,
    budget: int = BATCH,
) -> DeliveryResult:
    """Entrega os pendentes da empresa que já podem ser tentados. Sem commit."""
    now = now or utcnow()
    result = DeliveryResult()
    rows = (
        await db.scalars(
            select(AutomationEvent)
            .where(
                AutomationEvent.tenant_id == tenant_id,
                AutomationEvent.status == "pendente",
                AutomationEvent.next_attempt_at <= now,
            )
            .order_by(AutomationEvent.seq)
            .limit(budget)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for e in rows:
        error = (
            await _post(http, platform, e)
            if platform.ready
            else "n8n não configurado na plataforma"
        )
        e.attempts += 1
        if error is None:
            e.status, e.delivered_at, e.next_attempt_at, e.last_error = "entregue", now, None, None
            result.delivered += 1
            continue
        e.last_error = error
        if not platform.ready or now - e.created_at >= GIVE_UP_AFTER:
            e.status, e.next_attempt_at = "falhou", None
            result.failed += 1
        else:
            e.next_attempt_at = now + wait_after(e.attempts)
            result.retried += 1
    await db.flush()
    return result


async def low_stock(db: AsyncSession, tenant_id: uuid.UUID, now: datetime | None = None) -> int:
    """Avisa as variantes que cruzaram o limite (de acima para igual ou abaixo) desde a
    última rodada. Variante que nunca teve estoque não conta. Sem commit."""
    cfg = await _active(db, tenant_id, "estoque.baixo")
    if cfg is None:
        return 0
    now = now or utcnow()
    on_hand = (
        select(Balance.variant_id, func.sum(Balance.on_hand).label("qty"))
        .where(Balance.tenant_id == tenant_id)
        .group_by(Balance.variant_id)
        .subquery()
    )
    reserved = (
        select(ReservationItem.variant_id, func.sum(ReservationItem.quantity).label("qty"))
        .join(Reservation, Reservation.id == ReservationItem.reservation_id)
        .where(
            Reservation.tenant_id == tenant_id,
            Reservation.status == "ativa",
            Reservation.expires_at > now,
        )
        .group_by(ReservationItem.variant_id)
        .subquery()
    )
    available = on_hand.c.qty - func.coalesce(reserved.c.qty, 0)
    rows = (
        await db.execute(
            select(Variant.id, Variant.sku, Product.name, available)
            .join(on_hand, on_hand.c.variant_id == Variant.id)
            .outerjoin(reserved, reserved.c.variant_id == Variant.id)
            .join(Product, Product.id == Variant.product_id)
            .where(
                Variant.tenant_id == tenant_id,
                Variant.status == "ativo",
                Product.status == "ativo",
            )
        )
    ).all()
    low = {r[0]: r for r in rows if r[3] <= cfg.low_stock_threshold}
    marked = set(
        (
            await db.scalars(
                select(LowStockMark.variant_id).where(LowStockMark.tenant_id == tenant_id)
            )
        ).all()
    )
    recovered = marked - low.keys()
    if recovered:
        await db.execute(
            delete(LowStockMark).where(
                LowStockMark.tenant_id == tenant_id, LowStockMark.variant_id.in_(recovered)
            )
        )
    new = sorted(low.keys() - marked)[:LOW_STOCK_PER_ROUND]
    options = await variant_options(db, tenant_id, new)
    for vid in new:
        _, sku, name, qty = low[vid]
        grade = " / ".join(f"{o.attribute}: {o.value}" for o in options.get(vid, []))
        data = {
            "variant_id": str(vid),
            "sku": sku,
            "product": name,
            "options": grade or None,
            "available": _qty(Decimal(qty)),
            "threshold": cfg.low_stock_threshold,
        }
        await _enqueue(db, cfg, "estoque.baixo", data, now)
        db.add(LowStockMark(tenant_id=tenant_id, variant_id=vid, created_at=now))
    await db.flush()
    return len(new)


async def _orders_reaching(
    db: AsyncSession, tenant_id: uuid.UUID, status: str, start: datetime, end: datetime
) -> tuple[int, Decimal]:
    ids = (
        select(OrderEvent.order_id)
        .where(
            OrderEvent.tenant_id == tenant_id,
            OrderEvent.to_status == status,
            OrderEvent.created_at >= start,
            OrderEvent.created_at < end,
        )
        .distinct()
        .subquery()
    )
    count, total = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(Order.total), 0)).where(
                Order.tenant_id == tenant_id, Order.id.in_(select(ids.c.order_id))
            )
        )
    ).one()
    return int(count), Decimal(total)


async def daily_summary(
    db: AsyncSession, tenant_id: uuid.UUID, now: datetime | None = None
) -> bool:
    """Grava o resumo do dia uma vez por dia, a partir da hora escolhida. Sem commit."""
    now = now or utcnow()
    cfg = await db.get(AutomationSettings, tenant_id, with_for_update=True)
    if cfg is None or not summary_due(cfg, now):
        return False
    today, start, end = local_day(now)
    new, _ = await _orders_reaching(db, tenant_id, "aguardando_pagamento", start, end)
    confirmed, confirmed_total = await _orders_reaching(db, tenant_id, "confirmado", start, end)
    cancelled, _ = await _orders_reaching(db, tenant_id, "cancelado", start, end)
    pos_count, pos_total = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(Order.total), 0))
            .select_from(PosSale)
            .join(Order, Order.id == PosSale.order_id)
            .where(
                PosSale.tenant_id == tenant_id,
                PosSale.created_at >= start,
                PosSale.created_at < end,
                PosSale.cancelled_at.is_(None),
            )
        )
    ).one()
    low = await db.scalar(
        select(func.count()).select_from(LowStockMark).where(LowStockMark.tenant_id == tenant_id)
    )
    data = {
        "date": today.isoformat(),
        "new_orders": new,
        "confirmed_orders": confirmed,
        "confirmed_total": _money(confirmed_total),
        "pos_sales": int(pos_count),
        "pos_total": _money(Decimal(pos_total)),
        "cancelled_orders": cancelled,
        "low_stock_variants": int(low or 0),
    }
    await _enqueue(db, cfg, "resumo.diario", data, now)
    cfg.last_summary_on = today
    await db.flush()
    return True


async def cleanup(db: AsyncSession, tenant_id: uuid.UUID, now: datetime | None = None) -> int:
    """Apaga da fila os entregues há mais de 30 dias (limpeza de fila, não de registro)."""
    now = now or utcnow()
    result = await db.execute(
        delete(AutomationEvent).where(
            AutomationEvent.tenant_id == tenant_id,
            AutomationEvent.status == "entregue",
            AutomationEvent.delivered_at < now - KEEP_DELIVERED,
        )
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]
