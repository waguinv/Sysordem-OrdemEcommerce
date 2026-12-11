"""Trilha de auditoria (AUD-001) contra Postgres real.

Prova quatro coisas: cada operação crítica deixa registro com ator, data e origem;
operação recusada não deixa registro; ninguém altera nem apaga o histórico; e uma
empresa não lê nem escreve no histórico de outra.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from conftest import Cenario, M
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.integration


def _registros(engine: Engine, tenant: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:  # dono do banco: confere por fora da API
        rows = conn.execute(
            text(
                "SELECT action, actor_user_id::text AS actor, origin, request_id, entity_type,"
                " entity_id, changes, occurred_at FROM audit_log"
                " WHERE tenant_id = :t ORDER BY occurred_at, action"
            ),
            {"t": tenant},
        )
        return [dict(r._mapping) for r in rows]


def _acoes(engine: Engine, tenant: str) -> list[str]:
    return [r["action"] for r in _registros(engine, tenant)]


def _ctx(conn: Any, user: str, tenant: str) -> None:
    conn.execute(
        text("SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"),
        {"u": user, "t": tenant},
    )


# ---------- o que é registrado ----------


def test_criar_empresa_registra_ator_origem_e_requisicao(
    entrar: Callable[..., TestClient], make_user: Callable[..., str], sync_engine: Engine
) -> None:
    make_user("ana@exemplo.com")
    ana = entrar("ana@exemplo.com")
    r = ana.post("/api/v1/tenants", json={"name": "Ateliê", "slug": "atelie"})
    assert r.status_code == 201, r.text
    (reg,) = _registros(sync_engine, r.json()["id"])
    assert reg["action"] == "empresa.criada"
    assert reg["actor"] == ana.get("/api/v1/me").json()["id"]
    assert reg["origin"] == "api"
    assert reg["request_id"] == r.headers["X-Request-ID"]
    assert reg["entity_type"] == "empresa" and reg["entity_id"] == r.json()["id"]
    assert reg["changes"] == {"slug": "atelie"}
    assert reg["occurred_at"] is not None


def test_renomear_registra_antes_e_depois(cenario: Cenario, sync_engine: Engine) -> None:
    assert cenario.bia.patch("/api/v1/tenant", json={"name": "Ateliê Novo"}).status_code == 200
    assert cenario.bia.patch("/api/v1/tenant", json={"name": "Ateliê Novo"}).status_code == 200
    renomeacoes = [
        r for r in _registros(sync_engine, cenario.a) if r["action"] == "empresa.renomeada"
    ]
    assert len(renomeacoes) == 1, "renomear para o mesmo nome não é mudança"
    assert renomeacoes[0]["changes"] == {"name": {"antes": "Ateliê A", "depois": "Ateliê Novo"}}
    assert renomeacoes[0]["actor"] == cenario.ids["bia"]


def test_trocar_papel_registra_antes_e_depois(cenario: Cenario, sync_engine: Engine) -> None:
    caio = cenario.ids["caio"]
    assert cenario.ana.patch(f"{M}/{caio}", json={"role": "administrador"}).status_code == 200
    assert cenario.ana.patch(f"{M}/{caio}", json={"role": "administrador"}).status_code == 200
    trocas = [
        r for r in _registros(sync_engine, cenario.a) if r["action"] == "membro.papel_alterado"
    ]
    assert len(trocas) == 1, "repetir o mesmo papel não é mudança"
    t = trocas[0]
    assert (t["actor"], t["entity_type"], t["entity_id"]) == (cenario.ids["ana"], "membro", caio)
    assert t["changes"] == {"role": {"antes": "equipe", "depois": "administrador"}}


def test_remover_e_sair_tem_acoes_distintas(cenario: Cenario, sync_engine: Engine) -> None:
    assert cenario.bia.delete(f"{M}/{cenario.ids['caio']}").status_code == 204
    assert cenario.bia.delete(f"{M}/{cenario.ids['bia']}").status_code == 204
    regs = {r["action"]: r for r in _registros(sync_engine, cenario.a)}
    removido, saiu = regs["membro.removido"], regs["membro.saiu"]
    assert (removido["actor"], removido["entity_id"]) == (cenario.ids["bia"], cenario.ids["caio"])
    assert removido["changes"] == {"role": "equipe"}
    assert (saiu["actor"], saiu["entity_id"]) == (cenario.ids["bia"], cenario.ids["bia"])
    assert saiu["changes"] == {"role": "administrador"}


def test_sem_dado_pessoal_no_registro(cenario: Cenario, sync_engine: Engine) -> None:
    cenario.ana.patch(f"{M}/{cenario.ids['caio']}", json={"role": "administrador"})
    cenario.ana.delete(f"{M}/{cenario.ids['bia']}")
    texto = json.dumps([r["changes"] for r in _registros(sync_engine, cenario.a)])
    for proibido in ("@", "Ana Dona", "Bia Admin", "Caio Equipe", "senha"):
        assert proibido not in texto


# ---------- operação recusada não deixa registro ----------


def test_operacao_recusada_nao_registra(cenario: Cenario, sync_engine: Engine) -> None:
    antes = _acoes(sync_engine, cenario.a)
    ids = cenario.ids
    assert cenario.ana.delete(f"{M}/{ids['ana']}").status_code == 409  # último dono
    assert cenario.bia.patch(f"{M}/{ids['ana']}", json={"role": "equipe"}).status_code == 403
    assert cenario.caio.patch("/api/v1/tenant", json={"name": "Tomada"}).status_code == 403
    assert cenario.ana.delete(f"{M}/{ids['dani']}").status_code == 404  # outra empresa
    assert _acoes(sync_engine, cenario.a) == antes
    assert _acoes(sync_engine, cenario.b) == ["empresa.criada"]


# ---------- somente inclusão ----------


def test_api_nao_altera_nem_apaga_historico(cenario: Cenario, app_engine: Engine) -> None:
    for sql in (
        "UPDATE audit_log SET action = 'adulterado'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ):
        with pytest.raises(DBAPIError, match=r"permission denied|privileg"):
            with app_engine.begin() as conn:
                _ctx(conn, cenario.ids["ana"], cenario.a)
                conn.execute(text(sql))


def test_nem_o_dono_do_banco_altera_historico(cenario: Cenario, sync_engine: Engine) -> None:
    for sql in ("UPDATE audit_log SET action = 'adulterado'", "DELETE FROM audit_log"):
        with pytest.raises(DBAPIError, match="append-only"):
            with sync_engine.begin() as conn:
                conn.execute(text(sql))
    assert "adulterado" not in _acoes(sync_engine, cenario.a)


# ---------- entre empresas ----------


def test_empresa_nao_le_nem_escreve_historico_de_outra(
    cenario: Cenario, app_engine: Engine
) -> None:
    with app_engine.begin() as conn:
        _ctx(conn, cenario.ids["dani"], cenario.b)
        vistos = {str(r[0]) for r in conn.execute(text("SELECT tenant_id FROM audit_log"))}
    assert vistos == {cenario.b}
    with pytest.raises(DBAPIError, match="row-level security"):
        with app_engine.begin() as conn:
            _ctx(conn, cenario.ids["dani"], cenario.b)
            conn.execute(
                text(
                    "INSERT INTO audit_log (id, tenant_id, occurred_at, origin, action,"
                    " entity_type, entity_id) VALUES (:id, :a, now(), 'api', 'forjado', 'x', 'x')"
                ),
                {"id": str(uuid.uuid4()), "a": cenario.a},
            )
