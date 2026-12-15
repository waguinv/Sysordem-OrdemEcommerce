"""Fixtures de integração: Postgres e Redis reais (na CI sempre; localmente só com os serviços)."""

import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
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
        # Chave de teste da cifra dos tokens de pagamento (nunca usada fora dos testes).
        "payments_key": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=",
        # Segunda etapa nas ações sensíveis (ADR-0039): desligada nos testes dos outros módulos;
        # test_mfa.py liga e confere a regra.
        "mfa_required_for_sensitive": False,
        "trial_one_per_owner": False,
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
        conn.execute(text("TRUNCATE users, tenants, payment_webhook_events CASCADE"))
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


# ---------- cenário com papéis (TEN-002) usado por test_members e test_audit ----------

M = "/api/v1/tenant/members"


@dataclass
class Cenario:
    ana: TestClient  # dona da empresa A
    bia: TestClient  # administradora de A
    caio: TestClient  # equipe de A
    dani: TestClient  # dona da empresa B (outra empresa)
    a: str
    b: str
    ids: dict[str, str]


def _uid(engine: Engine, email: str) -> str:
    with engine.connect() as conn:
        return str(
            conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar_one()
        )


def _vincular(engine: Engine, tenant: str, user: str, role: str) -> None:
    with engine.begin() as conn:  # dono do banco: prepara o cenário por fora da API
        conn.execute(
            text("INSERT INTO tenant_memberships VALUES (:t, :u, :r, now())"),
            {"t": tenant, "u": user, "r": role},
        )


def _ativar(c: TestClient, tenant: str) -> None:
    r = c.put("/api/v1/auth/active-tenant", json={"tenant_id": tenant})
    assert r.status_code == 200, r.text


@pytest.fixture
def cenario(
    entrar: Callable[..., TestClient], make_user: Callable[..., str], sync_engine: Engine
) -> Cenario:
    nomes = {"ana": "Ana Dona", "bia": "Bia Admin", "caio": "Caio Equipe", "dani": "Dani Outra"}
    for k, nome in nomes.items():
        make_user(f"{k}@exemplo.com", name=nome)
    ids = {k: _uid(sync_engine, f"{k}@exemplo.com") for k in nomes}
    ana, dani = entrar("ana@exemplo.com"), entrar("dani@exemplo.com")
    a = ana.post("/api/v1/tenants", json={"name": "Ateliê A", "slug": "atelie-a"}).json()["id"]
    b = dani.post("/api/v1/tenants", json={"name": "Brechó B", "slug": "brecho-b"}).json()["id"]
    _vincular(sync_engine, a, ids["bia"], "administrador")
    _vincular(sync_engine, a, ids["caio"], "equipe")
    bia, caio = entrar("bia@exemplo.com"), entrar("caio@exemplo.com")
    _ativar(bia, a)
    _ativar(caio, a)
    return Cenario(ana, bia, caio, dani, a, b, ids)
