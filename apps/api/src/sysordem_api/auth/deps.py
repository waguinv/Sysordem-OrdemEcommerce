"""Dependências HTTP do login: configuração, Redis e usuário da sessão atual."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.auth import service
from sysordem_api.auth.models import User, UserSession
from sysordem_api.config import Settings
from sysordem_api.db import get_db
from sysordem_api.errors import AppError


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_redis(request: Request) -> Redis:
    redis: Redis = request.app.state.redis
    return redis


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
DbDep = Annotated[AsyncSession, Depends(get_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]

NAO_AUTENTICADO = AppError(401, "nao_autenticado", "Sessão inválida ou expirada. Entre de novo.")


@dataclass(frozen=True)
class CurrentSession:
    session: UserSession
    user: User


async def optional_session(
    request: Request, db: DbDep, settings: SettingsDep
) -> CurrentSession | None:
    token = request.cookies.get(settings.cookie_name)
    if not token:
        return None
    found = await service.resolve_session(db, token, settings)
    return CurrentSession(*found) if found else None


async def require_session(
    current: Annotated[CurrentSession | None, Depends(optional_session)],
) -> CurrentSession:
    if current is None:
        raise NAO_AUTENTICADO
    return current


SessionDep = Annotated[CurrentSession, Depends(require_session)]
OptionalSessionDep = Annotated[CurrentSession | None, Depends(optional_session)]
