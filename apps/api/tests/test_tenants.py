"""Empresas e isolamento entre empresas (TEN-001, ADR-0016) contra Postgres real.

Regra 3 do CLAUDE.md: testar acesso cruzado entre empresas — pela API e direto no banco,
conectado como o papel da API (sysordem_app), para provar que o RLS segura mesmo se o código errar.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack

import pytest
from conftest import CSRF
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from sysordem_api.config import Settings
from sysordem_api.main import create_app

pytestmark = pytest.mark.integration

SENHA = "senha-forte-123"


@pytest.fixture
def entrar(settings: Settings) -> Iterator[Callable[[str], TestClient]]:
    with ExitStack() as stack:

        def _entrar(email: str) -> TestClient:
            c = stack.enter_context(TestClient(create_app(settings=settings), headers=CSRF))
            r = c.post("/api/v1/auth/login", json={"email": email, "password": SENHA})
            assert r.status_code == 200, r.text
            return c

        yield _entrar


def _criar_empresa(c: TestClient, nome: str, slug: str) -> str:
    r = c.post("/api/v1/tenants", json={"name": nome, "slug": slug})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


@pytest.fixture
def duas_empresas(
    entrar: Callable[[str], TestClient], make_user: Callable[..., str]
) -> tuple[TestClient, str, TestClient, str]:
    make_user("ana@exemplo.com")
    make_user("bia@exemplo.com")
    ana, bia = entrar("ana@exemplo.com"), entrar("bia@exemplo.com")
    a = _criar_empresa(ana, "Ateliê da Ana", "atelie-da-ana")
    b = _criar_empresa(bia, "Brechó da Bia", "brecho-da-bia")
    return ana, a, bia, b


def _ctx(conn: Connection, user: str | None, tenant: str | None) -> None:
    conn.execute(
        text("SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"),
        {"u": user or "", "t": tenant or ""},
    )


# ---------- pela API ----------


def test_criar_empresa_torna_dono_e_ativa(
    duas_empresas: tuple[TestClient, str, TestClient, str],
) -> None:
    ana, a, _, _ = duas_empresas
    assert ana.get("/api/v1/me").json()["active_tenant_id"] == a
    r = ana.get("/api/v1/tenant")
    assert r.status_code == 200 and r.json()["role"] == "dono"


def test_lista_so_as_proprias_empresas(
    duas_empresas: tuple[TestClient, str, TestClient, str],
) -> None:
    ana, a, bia, b = duas_empresas
    assert [t["id"] for t in ana.get("/api/v1/me/tenants").json()] == [a]
    assert [t["id"] for t in bia.get("/api/v1/me/tenants").json()] == [b]


def test_nao_ativa_empresa_alheia(duas_empresas: tuple[TestClient, str, TestClient, str]) -> None:
    ana, a, _, b = duas_empresas
    r = ana.put("/api/v1/auth/active-tenant", json={"tenant_id": b})
    assert r.status_code == 404 and r.json()["code"] == "empresa_nao_encontrada"
    # Empresa inexistente dá a mesma resposta (não revela se existe).
    r2 = ana.put("/api/v1/auth/active-tenant", json={"tenant_id": str(uuid.uuid4())})
    assert r2.status_code == 404 and r2.json()["code"] == "empresa_nao_encontrada"
    assert ana.get("/api/v1/tenant").json()["id"] == a


def test_slug_duplicado_e_reservado(duas_empresas: tuple[TestClient, str, TestClient, str]) -> None:
    ana, _, _, _ = duas_empresas
    dup = ana.post("/api/v1/tenants", json={"name": "Outra", "slug": "brecho-da-bia"})
    assert dup.status_code == 409 and dup.json()["code"] == "slug_em_uso"
    reservado = ana.post("/api/v1/tenants", json={"name": "Outra", "slug": "admin"})
    assert reservado.status_code == 422


def test_sem_empresa_ativa(
    entrar: Callable[[str], TestClient], make_user: Callable[..., str]
) -> None:
    make_user("cris@exemplo.com")
    c = entrar("cris@exemplo.com")
    r = c.get("/api/v1/tenant")
    assert r.status_code == 409 and r.json()["code"] == "sem_empresa_ativa"


def test_refresh_mantem_a_empresa_ativa(
    duas_empresas: tuple[TestClient, str, TestClient, str],
) -> None:
    ana, a, _, _ = duas_empresas
    assert ana.post("/api/v1/auth/refresh").status_code == 200
    assert ana.get("/api/v1/tenant").json()["id"] == a


def test_vinculo_removido_perde_acesso(
    duas_empresas: tuple[TestClient, str, TestClient, str], sync_engine: Engine
) -> None:
    ana, a, _, _ = duas_empresas
    with sync_engine.begin() as conn:  # como dono, fora da API
        conn.execute(text("DELETE FROM tenant_memberships WHERE tenant_id = :t"), {"t": a})
    r = ana.get("/api/v1/tenant")
    assert r.status_code == 409
    assert ana.get("/api/v1/me").json()["active_tenant_id"] is None


# ---------- direto no banco, como sysordem_app ----------


def test_rls_sem_contexto_nao_ve_nada(
    duas_empresas: tuple[TestClient, str, TestClient, str], app_engine: Engine
) -> None:
    with app_engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0
        assert conn.execute(text("SELECT count(*) FROM tenant_memberships")).scalar_one() == 0


def test_rls_contexto_a_nao_le_nem_altera_b(
    duas_empresas: tuple[TestClient, str, TestClient, str],
    app_engine: Engine,
    sync_engine: Engine,
) -> None:
    _, a, _, b = duas_empresas
    with sync_engine.connect() as conn:
        ana_id = str(
            conn.execute(text("SELECT id FROM users WHERE email='ana@exemplo.com'")).scalar_one()
        )
    with app_engine.begin() as conn:
        _ctx(conn, ana_id, a)
        ids = {str(r[0]) for r in conn.execute(text("SELECT id FROM tenants"))}
        assert ids == {a}
        assert (
            conn.execute(
                text("UPDATE tenants SET name='invadida' WHERE id = :b"), {"b": b}
            ).rowcount
            == 0
        )
        assert (
            conn.execute(
                text("DELETE FROM tenant_memberships WHERE tenant_id = :b"), {"b": b}
            ).rowcount
            == 0
        )

    # Inserir vínculo na empresa B estando na A: o banco recusa.
    with pytest.raises(DBAPIError), app_engine.begin() as conn:
        _ctx(conn, ana_id, a)
        conn.execute(
            text("INSERT INTO tenant_memberships VALUES (:b, :u, 'dono', now())"),
            {"b": b, "u": ana_id},
        )
    with sync_engine.connect() as conn:
        assert (
            conn.execute(text("SELECT name FROM tenants WHERE id=:b"), {"b": b}).scalar_one()
            == "Brechó da Bia"
        )


def test_contexto_nao_vaza_para_a_proxima_transacao(
    duas_empresas: tuple[TestClient, str, TestClient, str], app_engine: Engine
) -> None:
    _, a, _, _ = duas_empresas
    # pool_size=1: a mesma conexão física volta para a próxima transação.
    with app_engine.begin() as conn:
        _ctx(conn, None, a)
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 1
    with app_engine.begin() as conn:
        assert conn.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar() in (
            "",
            None,
        )
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0


def test_padrao_de_tabela_de_negocio(
    duas_empresas: tuple[TestClient, str, TestClient, str],
    app_engine: Engine,
    sync_engine: Engine,
) -> None:
    """A função de migração enable_tenant_isolation protege qualquer tabela nova."""
    _, a, _, b = duas_empresas
    with sync_engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS teste_negocio"))
        conn.execute(text("CREATE TABLE teste_negocio (tenant_id uuid NOT NULL, valor text)"))
        conn.execute(text("ALTER TABLE teste_negocio ENABLE ROW LEVEL SECURITY"))
        conn.execute(text("ALTER TABLE teste_negocio FORCE ROW LEVEL SECURITY"))
        conn.execute(
            text(
                "CREATE POLICY isolamento_empresa ON teste_negocio FOR ALL "
                "USING (tenant_id = app_tenant_id()) WITH CHECK (tenant_id = app_tenant_id())"
            )
        )
        conn.execute(text("GRANT SELECT, INSERT ON teste_negocio TO sysordem_app"))
    try:
        for tenant, valor in ((a, "da Ana"), (b, "da Bia")):
            with app_engine.begin() as conn:
                _ctx(conn, None, tenant)
                conn.execute(
                    text("INSERT INTO teste_negocio VALUES (:t, :v)"), {"t": tenant, "v": valor}
                )
        with app_engine.begin() as conn:
            _ctx(conn, None, a)
            assert [r[0] for r in conn.execute(text("SELECT valor FROM teste_negocio"))] == [
                "da Ana"
            ]
        with pytest.raises(DBAPIError), app_engine.begin() as conn:
            _ctx(conn, None, a)
            conn.execute(text("INSERT INTO teste_negocio VALUES (:t, 'intrusa')"), {"t": b})
    finally:
        with sync_engine.begin() as conn:
            conn.execute(text("DROP TABLE teste_negocio"))
