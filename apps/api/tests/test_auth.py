"""Login por sessão (ADR-0015) contra Postgres e Redis reais."""

import asyncio
import hashlib
from collections.abc import Callable

import pytest
from conftest import COOKIE, CSRF, make_settings
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy import Engine, text

from sysordem_api.auth.ratelimit import LoginLimiter
from sysordem_api.config import Settings
from sysordem_api.main import create_app

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/me"
SENHA = "senha-forte-123"


def test_login_cria_sessao_com_cookie_protegido(
    client: TestClient, make_user: Callable[..., str]
) -> None:
    make_user()
    r = client.post(LOGIN, json={"email": "  ANA@Exemplo.com ", "password": SENHA})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "ana@exemplo.com"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    me = client.get(ME)
    assert me.status_code == 200
    assert me.json()["email"] == "ana@exemplo.com"


def test_erro_identico_para_senha_errada_e_email_inexistente(
    client: TestClient, make_user: Callable[..., str]
) -> None:
    make_user()
    errada = client.post(LOGIN, json={"email": "ana@exemplo.com", "password": "outra-senha-x"})
    inexistente = client.post(LOGIN, json={"email": "nao@existe.com", "password": SENHA})
    assert errada.status_code == inexistente.status_code == 401
    a, b = errada.json(), inexistente.json()
    assert (
        (a["code"], a["message"])
        == (b["code"], b["message"])
        == (
            "credenciais_invalidas",
            "E-mail ou senha inválidos.",
        )
    )
    assert "set-cookie" not in errada.headers


def test_usuario_bloqueado_nao_entra(client: TestClient, make_user: Callable[..., str]) -> None:
    make_user(is_active=False)
    assert (
        client.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA}).status_code == 401
    )


def test_sem_sessao_me_responde_401(client: TestClient) -> None:
    r = client.get(ME)
    assert r.status_code == 401
    assert r.json()["code"] == "nao_autenticado"


def test_limite_de_tentativas_bloqueia_ate_a_senha_certa(
    settings: Settings, make_user: Callable[..., str]
) -> None:
    make_user()
    app = create_app(settings=make_settings(login_max_failures_per_email=3))
    with TestClient(app, headers=CSRF) as c:
        for _ in range(3):
            assert (
                c.post(
                    LOGIN, json={"email": "ana@exemplo.com", "password": "errada-123"}
                ).status_code
                == 401
            )
        r = c.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    assert r.status_code == 429
    assert r.json()["code"] == "tentativas_demais"
    assert int(r.headers["Retry-After"]) > 0


def test_logout_revoga_a_sessao(client: TestClient, make_user: Callable[..., str]) -> None:
    make_user()
    client.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    token = client.cookies.get(COOKIE)
    r = client.post("/api/v1/auth/logout")
    assert r.status_code == 204
    assert "Max-Age=0" in r.headers["set-cookie"] or "expires=" in r.headers["set-cookie"].lower()
    # Mesmo reenviando o token antigo, a sessão não vale mais.
    client.cookies.clear()
    client.cookies.set(COOKIE, token or "")
    assert client.get(ME).status_code == 401


def test_refresh_troca_o_token_e_invalida_o_antigo(
    client: TestClient, make_user: Callable[..., str], sync_engine: Engine
) -> None:
    make_user()
    client.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    antigo = client.cookies.get(COOKIE)
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text
    novo = client.cookies.get(COOKIE)
    assert novo and antigo and novo != antigo

    client.cookies.clear()
    client.cookies.set(COOKIE, antigo)
    assert client.get(ME).status_code == 401
    client.cookies.clear()
    client.cookies.set(COOKIE, novo)
    assert client.get(ME).status_code == 200

    # O limite absoluto não é estendido pela troca.
    with sync_engine.connect() as conn:
        limites = conn.execute(text("SELECT DISTINCT absolute_expires_at FROM user_sessions")).all()
    assert len(limites) == 1


def test_sessao_ociosa_expira(
    client: TestClient, make_user: Callable[..., str], sync_engine: Engine
) -> None:
    make_user()
    client.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    with sync_engine.begin() as conn:
        conn.execute(text("UPDATE user_sessions SET idle_expires_at = now() - interval '1 second'"))
    assert client.get(ME).status_code == 401


def test_banco_guarda_so_hashes(
    client: TestClient, make_user: Callable[..., str], sync_engine: Engine
) -> None:
    make_user()
    client.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    token = client.cookies.get(COOKIE) or ""
    with sync_engine.connect() as conn:
        stored = conn.execute(text("SELECT token_hash FROM user_sessions")).scalar_one()
        pw = conn.execute(text("SELECT password_hash FROM users")).scalar_one()
    assert bytes(stored) == hashlib.sha256(token.encode()).digest()
    assert token.encode() not in bytes(stored)
    assert pw.startswith("$argon2id$") and SENHA not in pw


def test_validacao_nao_devolve_a_senha_enviada(client: TestClient) -> None:
    r = client.post(LOGIN, json={"email": "nao-e-email", "password": "senha-super-secreta"})
    assert r.status_code == 422
    assert r.json()["code"] == "dados_invalidos"
    assert "senha-super-secreta" not in r.text


def test_login_sem_cabecalho_csrf_e_recusado(client: TestClient) -> None:
    r = client.post(
        LOGIN,
        json={"email": "ana@exemplo.com", "password": SENHA},
        headers={"X-Requested-With": ""},
    )
    assert r.status_code == 403


def test_limite_e_atomico_sob_rajada(settings: Settings) -> None:
    async def rajada() -> list[int]:
        redis = Redis.from_url(settings.redis_url.get_secret_value())
        try:
            limiter = LoginLimiter(redis, window_s=60, max_email=3, max_ip=1000)
            return await asyncio.gather(
                *(limiter.attempt("alvo@exemplo.com", "198.51.100.1") for _ in range(20))
            )
        finally:
            await redis.aclose()

    liberadas = [w for w in asyncio.run(rajada()) if w == 0]
    assert len(liberadas) == 3


def test_refresh_concorrente_so_um_vence(client: TestClient, make_user: Callable[..., str]) -> None:
    make_user()
    client.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    antigo = client.cookies.get(COOKIE) or ""
    primeiro = client.post("/api/v1/auth/refresh")
    assert primeiro.status_code == 200
    client.cookies.clear()
    client.cookies.set(COOKIE, antigo)  # segunda aba ainda com o token antigo
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_redis_fora_do_ar_falha_fechado(settings: Settings, make_user: Callable[..., str]) -> None:
    make_user()
    app = create_app(settings=make_settings(redis_url="redis://127.0.0.1:1/0"))
    with TestClient(app, headers=CSRF) as c:
        r = c.post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    assert r.status_code == 503
    assert r.json()["code"] == "servico_indisponivel"
