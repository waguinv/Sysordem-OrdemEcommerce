"""Tabelas do frete (SHP-001 parte A, ADR-0032; migração 0018). Todas com RLS.

- `shipping_accounts`: conta do provedor conectada, com tokens cifrados.
- `shipping_settings`: CEP de origem da loja.
- `delivery_settings` e `delivery_zones`: formas de entrega (SHP-002, ADR-0034; migração 0019).
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


class ShippingAccount(Base):
    __tablename__ = "shipping_accounts"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # conectada | expirada
    external_user_id: Mapped[str] = mapped_column(String(40))
    account_label: Mapped[str | None] = mapped_column(String(120))
    live_mode: Mapped[bool] = mapped_column(Boolean)
    key_id: Mapped[str] = mapped_column(String(20))
    access_token_enc: Mapped[bytes] = mapped_column(LargeBinary)
    refresh_token_enc: Mapped[bytes] = mapped_column(LargeBinary)
    token_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    connected_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ShippingSettings(Base):
    __tablename__ = "shipping_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    origin_zip_code: Mapped[str | None] = mapped_column(String(8))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))


class DeliverySettings(Base):
    __tablename__ = "delivery_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    pickup_enabled: Mapped[bool] = mapped_column(Boolean)
    pickup_instructions: Mapped[str | None] = mapped_column(String(300))
    pickup_ready_days: Mapped[int] = mapped_column(SmallInteger)
    local_enabled: Mapped[bool] = mapped_column(Boolean)
    carrier_enabled: Mapped[bool] = mapped_column(Boolean)
    carrier_services: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    carrier_extra_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    carrier_extra_days: Mapped[int] = mapped_column(SmallInteger)
    free_min_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    free_applies_to: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    package_weight_grams: Mapped[int | None] = mapped_column(Integer)
    package_height_cm: Mapped[int | None] = mapped_column(SmallInteger)
    package_width_cm: Mapped[int | None] = mapped_column(SmallInteger)
    package_length_cm: Mapped[int | None] = mapped_column(SmallInteger)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))


class DeliveryZone(Base):
    __tablename__ = "delivery_zones"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    name: Mapped[str] = mapped_column(String(60))
    zip_start: Mapped[str] = mapped_column(String(8))
    zip_end: Mapped[str] = mapped_column(String(8))
    fee: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    days_min: Mapped[int] = mapped_column(SmallInteger)
    days_max: Mapped[int] = mapped_column(SmallInteger)
    active: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
