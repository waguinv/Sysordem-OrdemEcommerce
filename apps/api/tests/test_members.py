"""Permissões por papel e gestão de membros (TEN-002, ADR-0017) contra Postgres real.

Cenários negativos primeiro: quem não tem a permissão é barrado no backend, e nenhuma
operação alcança membros de outra empresa (regra 3 do CLAUDE.md).
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

pytestmark = pytest.mark.integration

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


def _papel(engine: Engine, tenant: str, user: str) -> str | None:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT role FROM tenant_memberships WHERE tenant_id = :t AND user_id = :u"),
            {"t": tenant, "u": user},
        ).scalar_one_or_none()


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


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


# ---------- /me/permissions ----------


def test_permissoes_por_papel(cenario: Cenario) -> None:
    dono = cenario.ana.get("/api/v1/me/permissions").json()
    assert dono == {
        "role": "dono",
        "permissions": ["empresa.editar", "empresa.ver", "membros.gerenciar", "membros.ver"],
    }
    assert cenario.caio.get("/api/v1/me/permissions").json() == {
        "role": "equipe",
        "permissions": ["empresa.ver"],
    }


def test_permissoes_sem_empresa_ativa(
    entrar: Callable[..., TestClient], make_user: Callable[..., str]
) -> None:
    make_user("eva@exemplo.com")
    _erro(entrar("eva@exemplo.com").get("/api/v1/me/permissions"), 409, "sem_empresa_ativa")


# ---------- equipe é barrada ----------


def test_equipe_nao_ve_nem_gerencia(cenario: Cenario) -> None:
    caio, ids = cenario.caio, cenario.ids
    _erro(caio.get(M), 403, "sem_permissao")
    _erro(caio.patch("/api/v1/tenant", json={"name": "Tomada"}), 403, "sem_permissao")
    _erro(caio.patch(f"{M}/{ids['caio']}", json={"role": "dono"}), 403, "sem_permissao")
    _erro(caio.delete(f"{M}/{ids['bia']}"), 403, "sem_permissao")
    assert _papel_api(cenario) == {"ana": "dono", "bia": "administrador", "caio": "equipe"}


def _papel_api(c: Cenario) -> dict[str, str]:
    r = c.ana.get(M)
    assert r.status_code == 200, r.text
    return {m["email"].split("@")[0]: m["role"] for m in r.json()}


# ---------- listar e editar ----------


def test_admin_lista_membros_so_da_empresa_ativa(cenario: Cenario) -> None:
    r = cenario.bia.get(M)
    assert r.status_code == 200, r.text
    assert [m["name"] for m in r.json()] == ["Ana Dona", "Bia Admin", "Caio Equipe"]
    assert "dani@exemplo.com" not in r.text
    assert {"user_id", "name", "email", "role", "joined_at"} == set(r.json()[0])


def test_editar_nome_da_empresa(cenario: Cenario) -> None:
    r = cenario.bia.patch("/api/v1/tenant", json={"name": "  Ateliê Novo  "})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Ateliê Novo" and r.json()["slug"] == "atelie-a"
    assert cenario.ana.get("/api/v1/tenant").json()["name"] == "Ateliê Novo"
    assert cenario.dani.get("/api/v1/tenant").json()["name"] == "Brechó B"


def test_editar_exige_csrf(cenario: Cenario) -> None:
    r = cenario.ana.patch(
        "/api/v1/tenant", json={"name": "Sem CSRF"}, headers={"X-Requested-With": ""}
    )
    _erro(r, 403, "csrf")


# ---------- trocar papel ----------


def test_admin_promove_equipe_mas_nao_mexe_em_dono(cenario: Cenario) -> None:
    bia, ids = cenario.bia, cenario.ids
    r = bia.patch(f"{M}/{ids['caio']}", json={"role": "administrador"})
    assert r.status_code == 200 and r.json()["role"] == "administrador", r.text
    _erro(bia.patch(f"{M}/{ids['caio']}", json={"role": "dono"}), 403, "sem_permissao")
    _erro(bia.patch(f"{M}/{ids['bia']}", json={"role": "dono"}), 403, "sem_permissao")
    _erro(bia.patch(f"{M}/{ids['ana']}", json={"role": "equipe"}), 403, "sem_permissao")
    _erro(bia.delete(f"{M}/{ids['ana']}"), 403, "sem_permissao")
    assert _papel_api(cenario) == {"ana": "dono", "bia": "administrador", "caio": "administrador"}


def test_papel_invalido(cenario: Cenario) -> None:
    r = cenario.ana.patch(f"{M}/{cenario.ids['caio']}", json={"role": "superadmin"})
    _erro(r, 422, "dados_invalidos")


def test_ultimo_dono_nao_sai_nem_e_rebaixado(cenario: Cenario, sync_engine: Engine) -> None:
    ana, ids = cenario.ana, cenario.ids
    _erro(ana.patch(f"{M}/{ids['ana']}", json={"role": "administrador"}), 409, "ultimo_dono")
    _erro(ana.delete(f"{M}/{ids['ana']}"), 409, "ultimo_dono")
    # Com um segundo dono, o primeiro pode se rebaixar; aí o segundo vira o último.
    assert ana.patch(f"{M}/{ids['bia']}", json={"role": "dono"}).status_code == 200
    assert ana.patch(f"{M}/{ids['ana']}", json={"role": "equipe"}).status_code == 200
    _erro(cenario.bia.delete(f"{M}/{ids['bia']}"), 409, "ultimo_dono")
    assert _papel(sync_engine, cenario.a, ids["bia"]) == "dono"


def test_rebaixar_quem_age_vale_na_hora(cenario: Cenario, sync_engine: Engine) -> None:
    """O papel é relido no banco: quem perdeu o cargo não age com o papel antigo."""
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE tenant_memberships SET role = 'equipe' WHERE user_id = :u"),
            {"u": cenario.ids["bia"]},
        )
    _erro(cenario.bia.get(M), 403, "sem_permissao")
    _erro(cenario.bia.delete(f"{M}/{cenario.ids['caio']}"), 403, "sem_permissao")


def test_donos_se_rebaixando_ao_mesmo_tempo(cenario: Cenario, sync_engine: Engine) -> None:
    ana, bia, ids = cenario.ana, cenario.bia, cenario.ids
    assert ana.patch(f"{M}/{ids['bia']}", json={"role": "dono"}).status_code == 200

    def rebaixar_a_si(par: tuple[TestClient, str]) -> httpx.Response:
        cliente, quem = par
        return cliente.patch(f"{M}/{ids[quem]}", json={"role": "equipe"})

    with ThreadPoolExecutor(2) as pool:
        r1, r2 = pool.map(rebaixar_a_si, [(ana, "ana"), (bia, "bia")])
    assert sorted([r1.status_code, r2.status_code]) == [200, 409], (r1.text, r2.text)
    donos = [u for u in ("ana", "bia") if _papel(sync_engine, cenario.a, ids[u]) == "dono"]
    assert len(donos) == 1


# ---------- remover e sair ----------


def test_membro_sai_da_empresa(cenario: Cenario) -> None:
    caio = cenario.caio
    assert caio.delete(f"{M}/{cenario.ids['caio']}").status_code == 204
    _erro(caio.get("/api/v1/tenant"), 409, "sem_empresa_ativa")
    assert caio.get("/api/v1/me").json()["active_tenant_id"] is None
    assert caio.get("/api/v1/me/tenants").json() == []


def test_removido_perde_acesso_na_proxima_requisicao(cenario: Cenario) -> None:
    assert cenario.bia.delete(f"{M}/{cenario.ids['caio']}").status_code == 204
    _erro(cenario.caio.get("/api/v1/me/permissions"), 409, "sem_empresa_ativa")
    assert _papel_api(cenario) == {"ana": "dono", "bia": "administrador"}


def test_dono_remove_admin(cenario: Cenario, sync_engine: Engine) -> None:
    assert cenario.ana.delete(f"{M}/{cenario.ids['bia']}").status_code == 204
    assert _papel(sync_engine, cenario.a, cenario.ids["bia"]) is None


# ---------- entre empresas ----------


def test_nao_alcanca_membro_de_outra_empresa(cenario: Cenario, sync_engine: Engine) -> None:
    ana, dani = cenario.ana, cenario.ids["dani"]
    _erro(ana.patch(f"{M}/{dani}", json={"role": "equipe"}), 404, "membro_nao_encontrado")
    _erro(ana.delete(f"{M}/{dani}"), 404, "membro_nao_encontrado")
    assert _papel(sync_engine, cenario.b, dani) == "dono"
    # E do outro lado também: a dona de B não enxerga nem altera ninguém de A.
    r = cenario.dani.get(M)
    assert [m["name"] for m in r.json()] == ["Dani Outra"]
    for quem in ("ana", "bia", "caio"):
        uid = cenario.ids[quem]
        _erro(cenario.dani.delete(f"{M}/{uid}"), 404, "membro_nao_encontrado")
        assert _papel(sync_engine, cenario.a, uid) is not None


def test_usuario_sem_vinculo_algum(cenario: Cenario) -> None:
    _erro(
        cenario.ana.patch(f"{M}/00000000-0000-0000-0000-000000000000", json={"role": "equipe"}),
        404,
        "membro_nao_encontrado",
    )
