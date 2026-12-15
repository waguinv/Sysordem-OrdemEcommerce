"""Empresas e vínculos. Protegidas por RLS no banco (ADR-0016)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow
from sysordem_api.plans import models as _plans  # noqa: F401  (tenants.plan_code -> plans)

ROLES = ("dono", "administrador", "equipe")


class Tenant(Base):
    __tablename__ = "tenants"
    __table_args__ = (
        Index("uq_tenants_slug", "slug", unique=True),
        CheckConstraint("status IN ('ACTIVE', 'SUSPENDED')", name="ck_tenants_status"),
        CheckConstraint("grace_days BETWEEN 0 AND 60", name="ck_tenants_grace_days"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    # Plano e cobrança (SUB-001, ADR-0040). A situação (ACTIVE/GRACE/BLOCKED) é calculada.
    plan_code: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("plans.code", name="fk_tenants_plan_code"),
        default="padrao",
        server_default="padrao",
    )
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE", server_default="ACTIVE")
    trial: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    access_until: Mapped[date | None] = mapped_column(Date)
    grace_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7")
    blocked_by_central: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    contract_ref: Mapped[str | None] = mapped_column(String(60))


class TenantMembership(Base):
    __tablename__ = "tenant_memberships"
    __table_args__ = (
        Index("ix_tenant_memberships_user_id", "user_id"),
        CheckConstraint("role IN ('dono', 'administrador', 'equipe')", name="ck_memberships_role"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
