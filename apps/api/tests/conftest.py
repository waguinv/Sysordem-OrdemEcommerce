"""Fixtures de integração: Postgres e Redis reais (na CI sempre; localmente só com os serviços)."""

import os
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime

import pytest
import redis as redis_sync
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, insert, text

from sysordem_api import migrate
from sysordem_api.auth import passwords
from sysordem_api.auth.models import User
from sysordem_api.config import Settings
from sysordem_api.db import sqlalchemy_url
from sysordem_api.main import create_app

HAS_SERVICES = bool(os.environ.get("API_DATABASE_URL") and os.environ.get("API_REDIS_URL"))
CSRF = {"X-Requested-With": "sysordem"}
COOKIE = "sessao_teste"


def make_settings(**overrides: object) -> Settings:
    # Teste roda em http://testserver: cookie sem Secure (proibido fora de local/test).
    base: dict[str, object] = {"env": "test", "cookie_secure": False, "cookie_name": COOKIE}
    return Settings(**(base | overrides))  # type: ignore[arg-type]


@pytest.fixture(scope="session")
def settings() -> Settings:
    if not HAS_SERVICES:
        pytest.skip("API_DATABASE_URL/API_REDIS_URL não definidos")
    s = make_settings()
    migrate.upgrade(s.database_url.get_secret_value())
    return s


@pytest.fixture(scope="session")
def sync_engine(settings: Settings) -> Iterator[Engine]:
    engine = create_engine(sqlalchemy_url(settings.database_url.get_secret_value()))
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _limpa_estado(request: pytest.FixtureRequest) -> None:
    if "settings" not in request.fixturenames:
        return
    s: Settings = request.getfixturevalue("settings")
    engine: Engine = request.getfixturevalue("sync_engine")
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE users CASCADE"))
    redis_sync.from_url(s.redis_url.get_secret_value()).flushdb()


@pytest.fixture
def make_user(sync_engine: Engine) -> Callable[..., str]:
    def _make(
        email: str = "ana@exemplo.com", password: str = "senha-forte-123", **kw: object
    ) -> str:
        values = {
            "email": email,
            "name": "Ana Teste",
            "password_hash": passwords.hash_password(password),
            "is_active": True,
        } | kw
        now = datetime.now(UTC)
        values |= {"id": uuid.uuid4(), "created_at": now, "updated_at": now}
        with sync_engine.begin() as conn:
            conn.execute(insert(User).values(**values))
        return email

    return _make


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings=settings), headers=CSRF) as c:
        yield c
