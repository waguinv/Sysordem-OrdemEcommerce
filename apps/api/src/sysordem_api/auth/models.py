"""Tabelas de identidade. Usuário é global (pode ter acesso a várias empresas, via TEN-001)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Uuid,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow
from sysordem_api.tenants import models as _tenant_models  # noqa: F401  (FK para tenants)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_email", "email", unique=True),
        CheckConstraint("email = lower(email)", name="ck_users_email_minusculo"),
        CheckConstraint(
            "(mfa_enabled_at IS NULL) = (mfa_secret_enc IS NULL)", name="ck_users_mfa_consistente"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Guardado sempre em minúsculas; unicidade garantida pelo banco.
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    # Verificação em duas etapas (ADR-0039): segredos cifrados (AES-GCM, chave da plataforma).
    mfa_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    mfa_pending_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Último período de 30 s aceito: o mesmo código não vale duas vezes.
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger, default=None)


class UserSession(Base):
    """Sessão de login. Só o hash SHA-256 do token fica no banco (ADR-0015 §2)."""

    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("uq_user_sessions_token_hash", "token_hash", unique=True),
        Index("ix_user_sessions_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Empresa ativa da sessão; o vínculo é conferido de novo a cada requisição (ADR-0016 §4).
    active_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="SET NULL"), default=None
    )
    # Quando esta sessão passou pela segunda etapa (ADR-0039); None = só senha.
    mfa_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class RecoveryCode(Base):
    """Código de recuperação (ADR-0039 §4): só o SHA-256, vale uma vez."""

    __tablename__ = "user_recovery_codes"
    __table_args__ = (
        Index("uq_user_recovery_codes_hash", "code_hash", unique=True),
        Index("ix_user_recovery_codes_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    code_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class SecurityEvent(Base):
    """Evento de segurança da conta (ADR-0039 §8). Sem código, segredo nem IP."""

    __tablename__ = "user_security_events"
    __table_args__ = (
        CheckConstraint(
            "action IN ('mfa.ativada', 'mfa.desativada', 'mfa.codigos_gerados', "
            "'mfa.codigo_recuperacao_usado')",
            name="ck_user_security_events_acao",
        ),
        Index("ix_user_security_events_user", "user_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(40))
    session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
