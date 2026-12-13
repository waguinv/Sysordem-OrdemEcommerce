"""Tabelas da expedição (FUL-001 parte A, ADR-0030; migração 0016). Todas com RLS.

- `fulfillment_settings`: leitura obrigatória por empresa (sem linha: obrigatória).
- `fulfillment_tasks`: uma por pedido confirmado; quem separa e quem confere.
- `fulfillment_items`: linhas do pedido com separado, conferido e falta em aberto.
- `fulfillment_scans`: toda leitura, certa ou errada (acurácia e auditoria).
- `fulfillment_shortages`: faltas registradas e a decisão do gestor.
- `fulfillment_packages`: volumes fechados.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


class FulfillmentSettings(Base):
    __tablename__ = "fulfillment_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    scan_required: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))


class FulfillmentTask(Base):
    __tablename__ = "fulfillment_tasks"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_fulfillment_tasks_tenant_id"),
        UniqueConstraint("tenant_id", "order_id", name="uq_fulfillment_tasks_pedido"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_fulfillment_tasks_order",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(15))
    picker_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    packer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    picked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    packed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FulfillmentItem(Base):
    __tablename__ = "fulfillment_items"
    __table_args__ = (
        UniqueConstraint("task_id", "variant_id", name="uq_fulfillment_items_variante"),
        ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["fulfillment_tasks.tenant_id", "fulfillment_tasks.id"],
            name="fk_fulfillment_items_task",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    order_item_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    picked: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    checked: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    short: Mapped[Decimal] = mapped_column(Numeric(12, 3))


class FulfillmentScan(Base):
    __tablename__ = "fulfillment_scans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    stage: Mapped[str] = mapped_column(String(12))  # separacao | conferencia
    code: Mapped[str | None] = mapped_column(String(40))
    item_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    ok: Mapped[bool] = mapped_column(Boolean)
    manual: Mapped[bool] = mapped_column(Boolean)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FulfillmentShortage(Base):
    __tablename__ = "fulfillment_shortages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    item_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    reason: Mapped[str] = mapped_column(String(15))
    note: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(25))
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    movement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class FulfillmentPackage(Base):
    __tablename__ = "fulfillment_packages"
    __table_args__ = (UniqueConstraint("task_id", "number", name="uq_fulfillment_packages_numero"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    number: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    weight_grams: Mapped[int | None] = mapped_column(Integer)
    height_cm: Mapped[int | None] = mapped_column(Integer)
    width_cm: Mapped[int | None] = mapped_column(Integer)
    length_cm: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
