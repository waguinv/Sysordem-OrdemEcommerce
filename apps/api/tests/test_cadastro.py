"""Cadastro aberto (SUB-001, ADR-0043), com banco e Redis."""

import logging
from collections.abc import Callable

import pytest
from conftest import COOKIE, CSRF, make_settings
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.config import Settings
from sysordem_api.main import create_app

pytestmark = pytest.mark.integration

SIGNUP = "/api/v1/auth/signup"
SENHA = "senha-de-teste-123"


def _dados(email: str = "nova@exemplo.com.br", **kw: str) -> dict[str, str]:
    return {"name": "Nova Pessoa", "email": email, "password": SENHA} | kw


def test_cria_conta_entra_e_abre_empresa_no_teste(
    client: TestClient, sync_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    r = client.post(SIGNUP, json=_dados(email="  Nova@Exemplo.com.br "))
    assert r.status_code == 201, r.text
    assert r.json()["user"]["email"] == "nova@exemplo.com.br"
    assert COOKIE in r.cookies
    assert client.get("/api/v1/me").status_code == 200

    with sync_engine.connect() as conn:
        hash_, empresas = conn.execute(
            text(
                "SELECT u.password_hash, (SELECT count(*) FROM tenant_memberships m"
                " WHERE m.user_id = u.id) FROM users u WHERE u.email = 'nova@exemplo.com.br'"
            )
        ).one()
    assert SENHA not in hash_
    assert empresas == 0  # só a conta; a empresa vem depois

    r = client.post("/api/v1/tenants", json={"name": "Loja Nova", "slug": "loja-nova"})
    assert r.status_code == 201, r.text
    assert client.put("/api/v1/auth/active-tenant", json={"tenant_id": r.json()["id"]}).is_success
    plano = client.get("/api/v1/tenant/plan")
    assert plano.status_code == 200, plano.text
    assert plano.json()["trial"] is True

    textos = " ".join(rec.getMessage() for rec in caplog.records).lower()
    assert "nova@exemplo" not in textos
    assert "nova pessoa" not in textos


def test_email_ja_cadastrado(client: TestClient, make_user: Callable[..., str]) -> None:
    make_user("ana@exemplo.com.br")
    r = client.post(SIGNUP, json=_dados(email="ANA@exemplo.com.br"))
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "email_ja_cadastrado"
    assert COOKIE not in r.cookies


def test_dados_invalidos(client: TestClient) -> None:
    assert client.post(SIGNUP, json=_dados(password="curta")).status_code == 422
    assert client.post(SIGNUP, json=_dados(email="nao-e-email")).status_code == 422
    r = client.post(SIGNUP, json=_dados(name="   "))
    assert r.status_code == 422
    assert r.json()["code"] == "dados_invalidos"


def test_exige_cabecalho_csrf(settings: Settings) -> None:
    with TestClient(create_app(settings=settings)) as c:
        assert c.post(SIGNUP, json=_dados()).status_code == 403


def test_cadastro_fechado(settings: Settings, sync_engine: Engine) -> None:
    fechado = make_settings(signup_enabled=False)
    with TestClient(create_app(settings=fechado), headers=CSRF) as c:
        r = c.post(SIGNUP, json=_dados())
    assert r.status_code == 403
    assert r.json()["code"] == "cadastro_fechado"
    with sync_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 0


def test_limite_por_email(client: TestClient, settings: Settings) -> None:
    codigos = [
        client.post(SIGNUP, json=_dados(email="alvo@exemplo.com.br")).status_code
        for _ in range(settings.access_max_per_email + 1)
    ]
    assert codigos[0] == 201
    assert set(codigos[1:-1]) == {409}
    assert codigos[-1] == 429
