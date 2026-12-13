"""WhatsApp da loja (MSG-001, ADR-0027)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


class MessagingSettings(Base):
    """Uma linha por empresa, criada na primeira alteração; sem linha: sem número e modo `link`."""

    __tablename__ = "messaging_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    whatsapp_number: Mapped[str | None] = mapped_column(String(11))
    mode: Mapped[str] = mapped_column(String(10), default="link")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
