"""Planos e auditoria da Central (SUB-001, ADR-0040).

Nenhuma das duas tabelas tem empresa: são da plataforma, sem RLS (como as de login).
A empresa aponta para o plano em `tenants.plan_code`."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


class Plan(Base):
    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    # {"produtos": 500, "usuarios": 5, "pedidos_mes": null}; null = sem limite.
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB)
    features: Mapped[list[str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class CentralAuditEntry(Base):
    """Ações da Central, com o operador. As que mexem numa empresa vão também para o
    `audit_log` dela (origem `central`)."""

    __tablename__ = "central_audit_log"
    __table_args__ = (Index("ix_central_audit_log_created_at", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    operator_user: Mapped[str] = mapped_column(String(60))
    operator_name: Mapped[str] = mapped_column(String(120))
    operator_profile: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(40))
    tenant_slug: Mapped[str | None] = mapped_column(String(40))
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(String(500))
