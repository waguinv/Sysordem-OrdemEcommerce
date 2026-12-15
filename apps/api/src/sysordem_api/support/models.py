"""Tabelas do suporte (ADR-0037). Todas com tenant_id e RLS (migração 0022)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    SmallInteger,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base


class SupportTicket(Base):
    """Chamado do "Preciso de ajuda". A própria linha é a caixa de saída para a Central."""

    __tablename__ = "support_tickets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    requester_name: Mapped[str] = mapped_column(String(120))
    requester_email: Mapped[str] = mapped_column(String(320))
    requester_role: Mapped[str] = mapped_column(String(30))
    tenant_label: Mapped[str] = mapped_column(String(200))
    screen_code: Mapped[str | None] = mapped_column(String(30))
    screen_name: Mapped[str] = mapped_column(String(120))
    screen_path: Mapped[str | None] = mapped_column(String(300))
    app_version: Mapped[str] = mapped_column(String(40))
    urgency: Mapped[str] = mapped_column(String(10))
    did_what: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text)
    happened: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12))  # novo | em_analise | resolvido
    central_ref: Mapped[str | None] = mapped_column(String(40))
    reply: Mapped[str | None] = mapped_column(Text)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    central_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unread: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery: Mapped[str] = mapped_column(String(10))  # enviando | enviado | falhou
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)
    last_error: Mapped[str | None] = mapped_column(String(60))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CentralEventSeen(Base):
    """Evento da Central já recebido (idempotência pelo `event_id`)."""

    __tablename__ = "support_central_events"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    ticket_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("support_tickets.id"))
    type: Mapped[str] = mapped_column(String(20))
    applied: Mapped[bool] = mapped_column(Boolean)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RemoteSupportRequest(Base):
    """Pedido de suporte remoto (ADR-0038). Sem o link: ele leva o acesso e não é guardado."""

    __tablename__ = "remote_support_requests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    ticket_number: Mapped[int | None] = mapped_column(Integer)
    link_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
