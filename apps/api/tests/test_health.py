"""Testes das rotas de saúde, sem dependências externas."""

from fastapi.testclient import TestClient

from sysordem_api.main import create_app


async def _ok() -> None:
    return None


async def _fail() -> None:
    raise ConnectionError("postgresql://usuario:senha-secreta@db/app")


def test_live_responde_sem_dependencias() -> None:
    with TestClient(create_app(checks={})) as client:
        r = client.get("/health/live")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ready_ok_quando_todas_as_verificacoes_passam() -> None:
    with TestClient(create_app(checks={"postgres": _ok, "redis": _ok})) as client:
        r = client.get("/health/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}


def test_ready_503_quando_uma_dependencia_falha() -> None:
    with TestClient(create_app(checks={"postgres": _fail, "redis": _ok})) as client:
        r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["checks"] == {"postgres": "falhou", "redis": "ok"}


def test_ready_nao_expoe_detalhes_do_erro(caplog: object) -> None:
    with TestClient(create_app(checks={"postgres": _fail})) as client:
        r = client.get("/health/ready")
    assert "senha-secreta" not in r.text
    assert "senha-secreta" not in str(getattr(caplog, "text", ""))
