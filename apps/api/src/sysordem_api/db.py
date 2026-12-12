"""Banco de dados: SQLAlchemy 2 assíncrono com driver psycopg 3 (spec 05)."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy import Connection, event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, SessionTransaction


class Base(DeclarativeBase):
    pass


def sqlalchemy_url(url: str) -> str:
    """Converte `postgresql://` (formato do .env) para o dialeto psycopg do SQLAlchemy."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def make_engine(url: str) -> AsyncEngine:
    return create_async_engine(sqlalchemy_url(url), pool_size=10, pool_pre_ping=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def utcnow() -> datetime:
    return datetime.now(UTC)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """Uma sessão de banco por requisição; quem altera dados faz commit explícito."""
    maker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with maker() as session:
        yield session


# ---------------------------------------------------------------------------
# Contexto de RLS (ADR-0016 §2): gravado no início de CADA transação da sessão,
# com set_config(..., true), que some ao fim da transação (conexão volta limpa ao pool).
_CTX_KEY = "sysordem_rls_ctx"
_SET_CTX = text(
    "SELECT set_config('app.user_id', :user_id, true), "
    "set_config('app.tenant_id', :tenant_id, true)"
)


@event.listens_for(Session, "after_begin")
def _apply_rls_context(
    session: Session, transaction: SessionTransaction, connection: Connection
) -> None:
    ctx: dict[str, Any] | None = session.info.get(_CTX_KEY)
    if ctx:
        connection.execute(_SET_CTX, ctx)


async def set_rls_context(
    db: AsyncSession, user_id: uuid.UUID | None, tenant_id: uuid.UUID | None = None
) -> None:
    """Define quem é o usuário e qual a empresa ativa para as políticas de RLS.

    Sem usuário só para o sistema (webhook conferido), sempre com a empresa já confirmada."""
    ctx = {
        "user_id": str(user_id) if user_id else "",
        "tenant_id": str(tenant_id) if tenant_id else "",
    }
    db.info[_CTX_KEY] = ctx
    if db.in_transaction():  # transação já aberta: aplica agora também
        await db.execute(_SET_CTX, ctx)
