"""Fixtures de integração: Postgres e Redis reais (na CI sempre; localmente só com os serviços)."""

import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import UTC, datetime

import pytest
import redis as redis_sync
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, insert, make_url, text

from sysordem_api import migrate
from sysordem_api.auth import passwords
from sysordem_api.auth.models import User
from sysordem_api.config import Settings
from sysordem_api.db import sqlalchemy_url
from sysordem_api.main import create_app

HAS_SERVICES = bool(os.environ.get("API_DATABASE_URL") and os.environ.get("API_REDIS_URL"))
# Testes: o dono vem do ambiente; a API conecta como sysordem_app (sujeito ao RLS, ADR-0016).
OWNER_URL = os.environ.get("API_MIGRATION_DATABASE_URL") or os.environ.get("API_DATABASE_URL", "")
APP_ROLE_PASSWORD = "app-teste-local"


def app_url() -> str:
    url = make_url(OWNER_URL).set(username="sysordem_app", password=APP_ROLE_PASSWORD)
    return url.render_as_string(hide_password=False)


CSRF = {"X-Requested-With": "sysordem"}
COOKIE = "sessao_teste"


def make_settings(**overrides: object) -> Settings:
    # Teste roda em http://testserver: cookie sem Secure (proibido fora de local/test).
    base: dict[str, object] = {
        "env": "test",
        "cookie_secure": False,
        "cookie_name": COOKIE,
        "database_url": app_url(),
    }
    return Settings(**(base | overrides))  # type: ignore[arg-type]


@pytest.fixture(scope="session")
def settings() -> Settings:
    if not HAS_SERVICES:
        pytest.skip("API_DATABASE_URL/API_REDIS_URL não definidos")
    owner = create_engine(sqlalchemy_url(OWNER_URL))
    with owner.begin() as conn:  # papel da API com login (em produção: provisionamento)
        conn.execute(
            text(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'sysordem_app') "
                "THEN CREATE ROLE sysordem_app; END IF; END $$"
            )
        )
        conn.execute(text(f"ALTER ROLE sysordem_app LOGIN PASSWORD '{APP_ROLE_PASSWORD}'"))
    owner.dispose()
    migrate.upgrade(OWNER_URL)
    return make_settings()


@pytest.fixture(scope="session")
def sync_engine(settings: Settings) -> Iterator[Engine]:
    """Conexão como DONO: prepara dados e confere o banco por fora da API."""
    engine = create_engine(sqlalchemy_url(OWNER_URL))
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _limpa_estado(request: pytest.FixtureRequest) -> None:
    if "settings" not in request.fixturenames:
        return
    s: Settings = request.getfixturevalue("settings")
    engine: Engine = request.getfixturevalue("sync_engine")
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE users, tenants CASCADE"))
    redis_sync.from_url(s.redis_url.get_secret_value()).flushdb()


@pytest.fixture(scope="session")
def app_engine(settings: Settings) -> Iterator[Engine]:
    """Conexão como sysordem_app: o que a API enxerga sob RLS."""
    engine = create_engine(sqlalchemy_url(settings.database_url.get_secret_value()), pool_size=1)
    yield engine
    engine.dispose()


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


@pytest.fixture
def entrar(settings: Settings) -> Iterator[Callable[[str], TestClient]]:
    """Abre um cliente já logado (cada um com seu cookie). Senha padrão do make_user."""
    with ExitStack() as stack:

        def _entrar(email: str, password: str = "senha-forte-123") -> TestClient:
            c = stack.enter_context(TestClient(create_app(settings=settings), headers=CSRF))
            r = c.post("/api/v1/auth/login", json={"email": email, "password": password})
            assert r.status_code == 200, r.text
            return c

        yield _entrar
