"""Verificação em duas etapas contra Postgres e Redis (FND-003, ADR-0039).

Ativar, login em duas etapas, códigos de recuperação, desligar e a regra das ações sensíveis.
O relógio da verificação é fixado (monkeypatch) para os códigos não dependerem do segundo
em que o teste roda.
"""

import asyncio
import base64
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import CSRF, OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.auth import mfa
from sysordem_api.config import Settings
from sysordem_api.db import make_engine, make_sessionmaker
from sysordem_api.main import create_app
from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
VERIFY = "/api/v1/auth/mfa/verify"
STATUS = "/api/v1/me/mfa"
SETUP = "/api/v1/me/mfa/setup"
CONFIRM = "/api/v1/me/mfa/confirm"
CODES = "/api/v1/me/mfa/recovery-codes"
DISABLE = "/api/v1/me/mfa/disable"
MEMBERS = "/api/v1/tenant/members"
SENHA = "senha-forte-123"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code
    return body


class Relogio:
    """Hora fixa da verificação; `andar()` passa para o próximo período de 30 s."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.agora = datetime(2026, 12, 15, 12, 0, 5, tzinfo=UTC)
        monkeypatch.setattr("sysordem_api.auth.mfa.utcnow", lambda: self.agora)
        monkeypatch.setattr("sysordem_api.auth.mfa_router.utcnow", lambda: self.agora)

    def codigo(self, segredo_b32: str, delta: int = 0) -> str:
        secret = base64.b32decode(segredo_b32 + "=" * (-len(segredo_b32) % 8))
        return mfa.totp(secret, mfa.current_step(self.agora) + delta)

    def andar(self, periodos: int = 1) -> None:
        self.agora += timedelta(seconds=30 * periodos)


@pytest.fixture
def relogio(monkeypatch: pytest.MonkeyPatch) -> Relogio:
    return Relogio(monkeypatch)


@pytest.fixture
def novo_cliente(settings: Settings) -> Iterator[Callable[[], TestClient]]:
    """Cliente sem sessão (cada um com seu cookie), fechado no fim do teste."""
    with ExitStack() as stack:

        def _novo() -> TestClient:
            return stack.enter_context(TestClient(create_app(settings=settings), headers=CSRF))

        yield _novo


def _ativar(c: TestClient, relogio: Relogio) -> tuple[str, list[str]]:
    segredo = _ok(c.post(SETUP))["secret"]
    codigos = _ok(c.post(CONFIRM, json={"code": relogio.codigo(segredo)}))["codes"]
    relogio.andar()
    return segredo, codigos


def _login_202(c: TestClient, email: str) -> str:
    r = c.post(LOGIN, json={"email": email, "password": SENHA})
    assert r.status_code == 202, r.text
    assert "set-cookie" not in r.headers  # sem sessão antes do código
    body = r.json()
    assert body["mfa_required"] is True
    return str(body["challenge"])


def test_ativar_e_entrar_em_duas_etapas(
    entrar: Callable[..., TestClient],
    make_user: Callable[..., str],
    novo_cliente: Callable[[], TestClient],
    relogio: Relogio,
    sync_engine: Engine,
) -> None:
    make_user("ana@exemplo.com")
    ana = entrar("ana@exemplo.com")
    s = _ok(ana.get(STATUS))
    assert (s["enabled"], s["available"], s["required"], s["recovery_codes_left"]) == (
        False,
        True,
        False,
        0,
    )

    segredo = _ok(ana.post(SETUP))["secret"]
    _erro(ana.post(CONFIRM, json={"code": "000000"}), 422, "codigo_invalido")
    # Um segundo setup troca o segredo pendente: o código do primeiro não vale mais.
    segredo = _ok(ana.post(SETUP))["secret"]
    codigos = _ok(ana.post(CONFIRM, json={"code": relogio.codigo(segredo)}))["codes"]
    assert len(codigos) == 10
    _erro(ana.post(SETUP), 409, "mfa_ja_ativa")

    s = _ok(ana.get(STATUS))
    assert s["enabled"] and s["session_verified"] and s["recovery_codes_left"] == 10
    assert s["recent_events"][0] == {
        "action": "mfa.ativada",
        "occurred_at": s["recent_events"][0]["occurred_at"],
        "this_session": True,
    }

    # O segredo fica cifrado: nem o texto base32 nem os bytes aparecem no banco.
    with sync_engine.connect() as conn:
        blob = conn.execute(
            text("SELECT mfa_secret_enc FROM users WHERE email = 'ana@exemplo.com'")
        ).scalar_one()
    assert segredo.encode() not in bytes(blob)

    # Login: senha certa responde 202 sem cookie; o código fecha o login.
    relogio.andar()
    c = novo_cliente()
    desafio = _login_202(c, "ana@exemplo.com")
    _erro(c.get("/api/v1/me"), 401, "nao_autenticado")
    _erro(c.post(VERIFY, json={"challenge": desafio, "code": "111111"}), 401, "codigo_invalido")
    codigo = relogio.codigo(segredo)
    _ok(c.post(VERIFY, json={"challenge": desafio, "code": codigo}))
    assert _ok(c.get("/api/v1/me"))["email"] == "ana@exemplo.com"
    assert _ok(c.get(STATUS))["session_verified"] is True

    # O desafio vale uma vez, e o mesmo código não vale num novo login.
    _erro(c.post(VERIFY, json={"challenge": desafio, "code": codigo}), 401, "desafio_expirado")
    d2 = _login_202(novo_cliente(), "ana@exemplo.com")
    _erro(c.post(VERIFY, json={"challenge": d2, "code": codigo}), 401, "codigo_invalido")


def test_desafio_some_depois_de_5_erros(
    entrar: Callable[..., TestClient],
    make_user: Callable[..., str],
    novo_cliente: Callable[[], TestClient],
    relogio: Relogio,
) -> None:
    make_user("ana@exemplo.com")
    segredo, _ = _ativar(entrar("ana@exemplo.com"), relogio)
    c = novo_cliente()
    desafio = _login_202(c, "ana@exemplo.com")
    for _ in range(5):
        _erro(c.post(VERIFY, json={"challenge": desafio, "code": "999999"}), 401, "codigo_invalido")
    certo = relogio.codigo(segredo)
    _erro(c.post(VERIFY, json={"challenge": desafio, "code": certo}), 401, "desafio_expirado")


def test_codigo_de_recuperacao_vale_uma_vez(
    entrar: Callable[..., TestClient],
    make_user: Callable[..., str],
    novo_cliente: Callable[[], TestClient],
    relogio: Relogio,
) -> None:
    make_user("ana@exemplo.com")
    _, codigos = _ativar(entrar("ana@exemplo.com"), relogio)
    c = novo_cliente()
    desafio = _login_202(c, "ana@exemplo.com")
    _ok(c.post(VERIFY, json={"challenge": desafio, "code": codigos[0].lower()}))
    s = _ok(c.get(STATUS))
    assert s["recovery_codes_left"] == 9
    assert s["recent_events"][0]["action"] == "mfa.codigo_recuperacao_usado"

    c2 = novo_cliente()
    d2 = _login_202(c2, "ana@exemplo.com")
    _erro(c2.post(VERIFY, json={"challenge": d2, "code": codigos[0]}), 401, "codigo_invalido")


def test_ativar_encerra_as_outras_sessoes(
    entrar: Callable[..., TestClient], make_user: Callable[..., str], relogio: Relogio
) -> None:
    make_user("ana@exemplo.com")
    celular, computador = entrar("ana@exemplo.com"), entrar("ana@exemplo.com")
    _ativar(computador, relogio)
    _erro(celular.get("/api/v1/me"), 401, "nao_autenticado")
    _ok(computador.get("/api/v1/me"))


def test_novos_codigos_e_desligar(
    entrar: Callable[..., TestClient],
    make_user: Callable[..., str],
    novo_cliente: Callable[[], TestClient],
    relogio: Relogio,
    sync_engine: Engine,
) -> None:
    make_user("ana@exemplo.com")
    ana = entrar("ana@exemplo.com")
    segredo, antigos = _ativar(ana, relogio)
    _erro(ana.post(CODES, json={"code": "123456"}), 422, "codigo_invalido")
    novos = _ok(ana.post(CODES, json={"code": relogio.codigo(segredo)}))["codes"]
    assert not set(novos) & set(antigos)
    c = novo_cliente()
    desafio = _login_202(c, "ana@exemplo.com")
    _erro(c.post(VERIFY, json={"challenge": desafio, "code": antigos[1]}), 401, "codigo_invalido")

    relogio.andar()  # horários diferentes: a lista de eventos vem do mais novo ao mais antigo
    _ok(ana.post(DISABLE, json={"code": relogio.codigo(segredo)}), 204)
    s = _ok(ana.get(STATUS))
    assert (s["enabled"], s["session_verified"], s["recovery_codes_left"]) == (False, False, 0)
    assert s["recent_events"][0]["action"] == "mfa.desativada"
    _erro(ana.post(DISABLE, json={"code": "123456"}), 409, "mfa_nao_ativa")
    with sync_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM user_recovery_codes")) == 0
    # Desligada: o login volta a ser só a senha.
    r = novo_cliente().post(LOGIN, json={"email": "ana@exemplo.com", "password": SENHA})
    assert r.status_code == 200, r.text


def test_erros_demais_bloqueiam_por_um_tempo(
    entrar: Callable[..., TestClient], make_user: Callable[..., str], relogio: Relogio
) -> None:
    make_user("ana@exemplo.com")
    ana = entrar("ana@exemplo.com")
    segredo = _ok(ana.post(SETUP))["secret"]
    for _ in range(mfa.MAX_FAILS_PER_USER):
        _erro(ana.post(CONFIRM, json={"code": "000000"}), 422, "codigo_invalido")
    _erro(ana.post(CONFIRM, json={"code": relogio.codigo(segredo)}), 429, "tentativas_demais")


def _exigir(*clients: TestClient) -> None:
    for c in clients:
        atual: Settings = c.app.state.settings  # type: ignore[attr-defined]
        c.app.state.settings = atual.model_copy(  # type: ignore[attr-defined]
            update={"mfa_required_for_sensitive": True}
        )


def test_acao_sensivel_exige_a_segunda_etapa(
    cenario: Cenario, relogio: Relogio, sync_engine: Engine
) -> None:
    _exigir(cenario.ana, cenario.caio)
    caio = f"{MEMBERS}/{cenario.ids['caio']}"
    assert _ok(cenario.ana.get(STATUS))["required"] is True
    assert _ok(cenario.caio.get(STATUS))["required"] is False

    # Sem a verificação: o caminho é ativar. Quem nem tem a permissão continua sem_permissao.
    body = _erro(cenario.ana.patch(caio, json={"role": "equipe"}), 403, "mfa_obrigatorio")
    assert body["details"] == {"acao": "ativar"}
    _erro(cenario.caio.patch(caio, json={"role": "equipe"}), 403, "sem_permissao")
    _ok(cenario.ana.get(MEMBERS))  # ver membros não é sensível

    _ativar(cenario.ana, relogio)
    _ok(cenario.ana.patch(caio, json={"role": "equipe"}))
    _ok(cenario.ana.post("/api/v1/auth/refresh"))  # trocar o token mantém a segunda etapa
    _ok(cenario.ana.patch(caio, json={"role": "equipe"}))

    # Ligada, mas esta sessão não passou pela segunda etapa: entrar de novo.
    with sync_engine.begin() as conn:
        conn.execute(text("UPDATE user_sessions SET mfa_verified_at = NULL"))
    body = _erro(cenario.ana.patch(caio, json={"role": "equipe"}), 403, "mfa_obrigatorio")
    assert body["details"] == {"acao": "entrar_de_novo"}


def test_suporte_desliga_pelo_servidor(
    entrar: Callable[..., TestClient], make_user: Callable[..., str], relogio: Relogio
) -> None:
    make_user("ana@exemplo.com")
    ana = entrar("ana@exemplo.com")
    _ativar(ana, relogio)

    async def desligar() -> tuple[bool, bool]:
        engine = make_engine(OWNER_URL)
        try:
            async with make_sessionmaker(engine)() as db:
                primeira = await mfa.disable_by_support(db, "ANA@exemplo.com ")
                segunda = await mfa.disable_by_support(db, "ana@exemplo.com")
                return primeira, segunda
        finally:
            await engine.dispose()

    assert asyncio.run(desligar()) == (True, False)
    _erro(ana.get(STATUS), 401, "nao_autenticado")  # sessões encerradas


def test_migracao_0024_desce_e_sobe(
    entrar: Callable[..., TestClient], make_user: Callable[..., str], sync_engine: Engine
) -> None:
    from alembic import command

    make_user("ana@exemplo.com")
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0023")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('user_recovery_codes')")) is None
            assert conn.scalar(text("SELECT count(*) FROM users")) == 1  # ninguém some
    finally:
        command.upgrade(cfg, "head")
    _ok(entrar("ana@exemplo.com").get(STATUS))
