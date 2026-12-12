"""Tabelas do estoque (ADR-0019). Todas com tenant_id e RLS (migração 0005).

Movimentos e seus itens são somente inclusão (gatilho e REVOKE na migração). O vínculo de
estorno sai de `reverses_id`, com índice único: um movimento é estornado uma vez só, sem
precisar atualizar o original.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("tenants.id"))


def _variant_fk(table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "variant_id"],
        ["product_variants.tenant_id", "product_variants.id"],
        name=f"fk_{table}_variant",
    )


def _warehouse_fk(table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "warehouse_id"],
        ["stock_warehouses.tenant_id", "stock_warehouses.id"],
        name=f"fk_{table}_warehouse",
    )


class Warehouse(Base):
    __tablename__ = "stock_warehouses"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_stock_warehouses_tenant_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(60))
    is_default: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Balance(Base):
    """Projeção do físico por depósito e variante; a fonte da verdade é o ledger."""

    __tablename__ = "stock_balances"
    __table_args__ = (_warehouse_fk("stock_balances"), _variant_fk("stock_balances"))

    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    on_hand: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Movement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_stock_movements_tenant_id"),
        _warehouse_fk("stock_movements"),
        ForeignKeyConstraint(
            ["tenant_id", "reverses_id"],
            ["stock_movements.tenant_id", "stock_movements.id"],
            name="fk_stock_movements_reverses",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    type: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(String(200))
    source_type: Mapped[str | None] = mapped_column(String(30))
    source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    reverses_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MovementItem(Base):
    __tablename__ = "stock_movement_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "movement_id"],
            ["stock_movements.tenant_id", "stock_movements.id"],
            name="fk_stock_movement_items_movement",
        ),
        _variant_fk("stock_movement_items"),
    )

    movement_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    on_hand_after: Mapped[Decimal] = mapped_column(Numeric(12, 3))


class Reservation(Base):
    __tablename__ = "stock_reservations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_stock_reservations_tenant_id"),
        _warehouse_fk("stock_reservations"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(12))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    movement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReservationItem(Base):
    __tablename__ = "stock_reservation_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["stock_reservations.tenant_id", "stock_reservations.id"],
            name="fk_stock_reservation_items_reservation",
        ),
        _variant_fk("stock_reservation_items"),
    )

    reservation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
