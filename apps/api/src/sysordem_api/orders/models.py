"""Tabelas de pedidos (ADR-0022). Todas com tenant_id e RLS (migração 0008).

O pedido guarda cópias (cliente, endereço, itens com preço) para mostrar sempre o que foi
vendido. Nada se apaga: cancelado continua lá, com o histórico em `order_events`.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("tenants.id"))


class OrderSettings(Base):
    """Uma linha por empresa, criada na primeira alteração; sem linha valem os padrões."""

    __tablename__ = "order_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    team_discount_limit: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    pending_minutes_online: Mapped[int] = mapped_column(Integer)
    pending_minutes_manual: Mapped[int] = mapped_column(Integer)
    last_number: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id"),
        UniqueConstraint("tenant_id", "number", name="uq_orders_number"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_orders_customer",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["stock_reservations.tenant_id", "stock_reservations.id"],
            name="fk_orders_reservation",
        ),
        Index("ix_orders_public_token", "public_token_hash", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(25))
    channel: Mapped[str] = mapped_column(String(15))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # Cópia do cliente (refeita a cada alteração do rascunho e ao fechar).
    customer_name: Mapped[str | None] = mapped_column(String(120))
    customer_kind: Mapped[str | None] = mapped_column(String(2))
    customer_document: Mapped[str | None] = mapped_column(String(14))
    customer_phone: Mapped[str | None] = mapped_column(String(11))
    customer_email: Mapped[str | None] = mapped_column(String(320))
    # Entrega e cópia do endereço.
    delivery_method: Mapped[str] = mapped_column(String(10))
    ship_label: Mapped[str | None] = mapped_column(String(30))
    ship_zip_code: Mapped[str | None] = mapped_column(String(8))
    ship_street: Mapped[str | None] = mapped_column(String(120))
    ship_number: Mapped[str | None] = mapped_column(String(10))
    ship_complement: Mapped[str | None] = mapped_column(String(60))
    ship_district: Mapped[str | None] = mapped_column(String(60))
    ship_city: Mapped[str | None] = mapped_column(String(60))
    ship_state: Mapped[str | None] = mapped_column(String(2))
    # Valores: desconto como informado; o resto travado ao fechar.
    discount_type: Mapped[str | None] = mapped_column(String(10))
    discount_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    discount_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    shipping_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    total: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    wholesale: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    payment_method: Mapped[str | None] = mapped_column(String(20))
    payment_note: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(String(500))
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    # Hash do código secreto da página do pedido da loja (ADR-0045); o código nunca é gravado.
    public_token_hash: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrderItem(Base):
    """Em rascunho só `variant_id` e `quantity` valem; o resto é a cópia gravada ao fechar."""

    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "variant_id", name="uq_order_items_variante"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_items_order",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_order_items_variant",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer)
    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    sku: Mapped[str | None] = mapped_column(String(40))
    product_name: Mapped[str | None] = mapped_column(String(120))
    options: Mapped[str | None] = mapped_column(String(200))
    unit: Mapped[str | None] = mapped_column(String(5))
    base_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    rule: Mapped[str | None] = mapped_column(String(10))
    price_list_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    total: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_events_order",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    from_status: Mapped[str | None] = mapped_column(String(25))
    to_status: Mapped[str] = mapped_column(String(25))
    reason: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
