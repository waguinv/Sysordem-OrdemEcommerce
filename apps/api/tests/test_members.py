"""Permissões por papel e gestão de membros (TEN-002, ADR-0017) contra Postgres real.

Cenários negativos primeiro: quem não tem a permissão é barrado no backend, e nenhuma
operação alcança membros de outra empresa (regra 3 do CLAUDE.md).
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx2 as httpx
import pytest
from conftest import Cenario, M
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

pytestmark = pytest.mark.integration


def _papel(engine: Engine, tenant: str, user: str) -> str | None:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT role FROM tenant_memberships WHERE tenant_id = :t AND user_id = :u"),
            {"t": tenant, "u": user},
        ).scalar_one_or_none()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


# ---------- /me/permissions ----------


def test_permissoes_por_papel(cenario: Cenario) -> None:
    dono = cenario.ana.get("/api/v1/me/permissions").json()
    assert dono == {
        "role": "dono",
        "permissions": [
            "caixa.conferir",
            "caixa.operar",
            "catalogo.editar",
            "catalogo.ver",
            "clientes.anonimizar",
            "clientes.documento",
            "clientes.editar",
            "clientes.ver",
            "custos.ver",
            "empresa.editar",
            "empresa.ver",
            "estoque.ajustar",
            "estoque.entrada",
            "estoque.ver",
            "financeiro.estornar",
            "financeiro.lancar",
            "financeiro.ver",
            "fornecedores.editar",
            "fornecedores.ver",
            "marca.editar",
            "membros.gerenciar",
            "membros.ver",
            "pagamentos.configurar",
            "pagamentos.ver",
            "pedidos.abaixo_custo",
            "pedidos.cancelar",
            "pedidos.confirmar",
            "pedidos.criar",
            "pedidos.desconto",
            "pedidos.expedir",
            "pedidos.ver",
        ],
    }
    assert cenario.caio.get("/api/v1/me/permissions").json() == {
        "role": "equipe",
        "permissions": [
            "caixa.operar",
            "catalogo.ver",
            "clientes.editar",
            "clientes.ver",
            "empresa.ver",
            "estoque.entrada",
            "estoque.ver",
            "pedidos.confirmar",
            "pedidos.criar",
            "pedidos.expedir",
            "pedidos.ver",
        ],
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
