"""Tabelas do frete (SHP-001 parte A, ADR-0032; migração 0018). Todas com RLS.

- `shipping_accounts`: conta do provedor conectada, com tokens cifrados.
- `shipping_settings`: CEP de origem da loja.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, LargeBinary, String, Uuid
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
