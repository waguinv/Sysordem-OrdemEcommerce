"""Empresas e isolamento entre empresas (TEN-001, ADR-0016) contra Postgres real.

Regra 3 do CLAUDE.md: testar acesso cruzado entre empresas — pela API e direto no banco,
conectado como o papel da API (sysordem_app), para provar que o RLS segura mesmo se o código errar.
"""

import asyncio
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from conftest import CSRF
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from sysordem_api.config import Settings
from sysordem_api.db import make_engine, make_sessionmaker, set_rls_context
from sysordem_api.main import create_app
from sysordem_api.migrations.rls import enable_tenant_isolation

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
        # A própria função usada nas migrações (GRANT vem dos privilégios padrão da 0002).
        with Operations.context(MigrationContext.configure(conn)):
            enable_tenant_isolation("teste_negocio")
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


def test_contexto_reaplicado_em_cada_transacao(settings: Settings) -> None:
    """O ouvinte after_begin repõe o contexto depois de commit; sessão nova começa sem."""
    tenant = str(uuid.uuid4())

    async def cenario() -> tuple[str, str, str]:
        engine = make_engine(settings.database_url.get_secret_value())
        sm = make_sessionmaker(engine)
        try:
            sql = text("SELECT current_setting('app.tenant_id', true)")
            async with sm() as db:
                await set_rls_context(db, uuid.uuid4(), uuid.UUID(tenant))  # sem transação aberta
                primeira = await db.scalar(sql)
                await db.commit()
                depois_do_commit = await db.scalar(sql)
            async with sm() as outra:
                nova = await outra.scalar(sql)
            return str(primeira), str(depois_do_commit), str(nova or "")
        finally:
            await engine.dispose()

    primeira, depois_do_commit, nova = asyncio.run(cenario())
    assert primeira == tenant
    assert depois_do_commit == tenant
    assert nova == ""


def test_toda_tabela_com_tenant_id_tem_rls(sync_engine: Engine) -> None:
    """Pega migração que esqueceu enable_tenant_isolation (os privilégios padrão já liberam)."""
    with sync_engine.connect() as conn:
        sem_rls = (
            conn.execute(
                text(
                    "SELECT c.relname FROM pg_class c"
                    " JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'"
                    " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id'"
                    " WHERE c.relkind = 'r' AND ("
                    "  NOT c.relrowsecurity OR NOT c.relforcerowsecurity"
                    "  OR NOT EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid))"
                )
            )
            .scalars()
            .all()
        )
    assert sem_rls == []


def test_rls_negativos_sem_empresa_ou_com_outra(
    duas_empresas: tuple[TestClient, str, TestClient, str],
    app_engine: Engine,
    sync_engine: Engine,
) -> None:
    _, a, _, b = duas_empresas
    with sync_engine.connect() as conn:
        ana_id = str(
            conn.execute(text("SELECT id FROM users WHERE email='ana@exemplo.com'")).scalar_one()
        )

    # Só usuário: vê as próprias empresas e vínculos, nada mais.
    with app_engine.begin() as conn:
        _ctx(conn, ana_id, None)
        assert {str(r[0]) for r in conn.execute(text("SELECT id FROM tenants"))} == {a}
        vinculos = {
            str(r[0]) for r in conn.execute(text("SELECT tenant_id FROM tenant_memberships"))
        }
        assert vinculos == {a}
    # Contexto A: vínculos de B invisíveis.
    with app_engine.begin() as conn:
        _ctx(conn, ana_id, a)
        assert (
            conn.execute(
                text("SELECT count(*) FROM tenant_memberships WHERE tenant_id = :b"), {"b": b}
            ).scalar_one()
            == 0
        )

    recusados = [
        (None, "INSERT INTO tenant_memberships VALUES (:a, :u, 'dono', now())"),
        (a, "INSERT INTO tenants VALUES (gen_random_uuid(), 'x', 'outra-empresa', now(), now())"),
        (a, "SELECT * FROM alembic_version"),
        (a, "ALTER TABLE tenants DISABLE ROW LEVEL SECURITY"),
    ]
    for tenant, sql in recusados:
        with pytest.raises(DBAPIError), app_engine.begin() as conn:
            _ctx(conn, ana_id, tenant)
            conn.execute(text(sql), {"a": a, "u": ana_id})


def test_trocar_empresa_exige_csrf(duas_empresas: tuple[TestClient, str, TestClient, str]) -> None:
    ana, a, _, _ = duas_empresas
    r = ana.put(
        "/api/v1/auth/active-tenant", json={"tenant_id": a}, headers={"X-Requested-With": ""}
    )
    assert r.status_code == 403
