"""Regras de login e sessão (ADR-0015). Não conhece HTTP: recebe dados, devolve resultados."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.auth import passwords
from sysordem_api.auth.models import User, UserSession
from sysordem_api.config import Settings
from sysordem_api.db import utcnow

# Evita uma escrita no banco a cada requisição: renova a ociosidade no máximo 1x por minuto.
TOUCH_INTERVAL = timedelta(minutes=1)


@dataclass(frozen=True)
class IssuedSession:
    token: str  # valor bruto: só vai para o cookie, nunca para banco ou log
    session: UserSession
    user: User


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def create_user(db: AsyncSession, email: str, name: str, password: str) -> User:
    user = User(
        email=normalize_email(email),
        name=name.strip(),
        password_hash=passwords.hash_password(password),
    )
    db.add(user)
    await db.commit()
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> User | None:
    user = await db.scalar(select(User).where(User.email == normalize_email(email)))
    stored = user.password_hash if user is not None else None
    valid, new_hash = await passwords.verify(password, stored)
    if not valid or user is None or not user.is_active:
        return None
    if new_hash is not None:
        user.password_hash = new_hash
        await db.commit()
    return user


def _new_session(
    db: AsyncSession,
    user: User,
    settings: Settings,
    absolute_expires_at: datetime | None = None,
) -> IssuedSession:
    """Adiciona a sessão à transação atual (sem commit)."""
    now = utcnow()
    absolute = absolute_expires_at or now + timedelta(days=settings.session_absolute_days)
    token = secrets.token_urlsafe(32)  # 256 bits
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        created_at=now,
        last_used_at=now,
        idle_expires_at=min(now + timedelta(hours=settings.session_idle_hours), absolute),
        absolute_expires_at=absolute,
    )
    db.add(session)
    return IssuedSession(token=token, session=session, user=user)


async def issue_session(
    db: AsyncSession, user: User, settings: Settings, mfa_verified_at: datetime | None = None
) -> IssuedSession:
    issued = _new_session(db, user, settings)
    issued.session.mfa_verified_at = mfa_verified_at  # ADR-0039: login com a segunda etapa
    await db.commit()
    return issued


async def resolve_session(
    db: AsyncSession, token: str, settings: Settings
) -> tuple[UserSession, User] | None:
    """Sessão válida e usuário ativo para o token do cookie, ou None."""
    now = utcnow()
    row = (
        await db.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(
                UserSession.token_hash == hash_token(token),
                UserSession.revoked_at.is_(None),
                UserSession.idle_expires_at > now,
                UserSession.absolute_expires_at > now,
                User.is_active.is_(True),
            )
        )
    ).first()
    if row is None:
        return None
    session, user = row.tuple()
    if now - session.last_used_at >= TOUCH_INTERVAL:
        session.last_used_at = now
        session.idle_expires_at = min(
            now + timedelta(hours=settings.session_idle_hours), session.absolute_expires_at
        )
        await db.commit()
    return session, user


async def revoke(db: AsyncSession, session_id: uuid.UUID) -> None:
    await db.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await db.commit()


async def rotate(
    db: AsyncSession, session: UserSession, user: User, settings: Settings
) -> IssuedSession | None:
    """Troca o token numa única transação: revoga o atual e emite outro com o MESMO limite
    absoluto. Se outra requisição já revogou este token (ex.: duas abas), devolve None."""
    revoked = await db.scalar(
        update(UserSession)
        .where(UserSession.id == session.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
        .returning(UserSession.id)
    )
    if revoked is None:
        await db.rollback()
        return None
    issued = _new_session(db, user, settings, absolute_expires_at=session.absolute_expires_at)
    issued.session.active_tenant_id = session.active_tenant_id  # mantém a empresa escolhida
    issued.session.mfa_verified_at = session.mfa_verified_at  # e a segunda etapa (ADR-0039)
    await db.commit()
    return issued
