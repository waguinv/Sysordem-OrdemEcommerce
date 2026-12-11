"""Envelope de erro, request_id e proteção CSRF."""

from fastapi.testclient import TestClient

from sysordem_api.main import create_app


def _client() -> TestClient:
    return TestClient(create_app(checks={}))


def test_404_no_envelope_com_request_id() -> None:
    with _client() as c:
        r = c.get("/api/v1/nao-existe")
    assert r.status_code == 404
    body = r.json()
    assert body["code"] == "nao_encontrado"
    assert body["request_id"] and r.headers["X-Request-ID"] == body["request_id"]


def test_metodo_que_altera_dados_sem_cabecalho_csrf_e_recusado() -> None:
    with _client() as c:
        r = c.post("/api/v1/auth/logout")
    assert r.status_code == 403
    assert r.json()["code"] == "csrf"


def test_cabecalho_csrf_errado_e_recusado() -> None:
    with _client() as c:
        r = c.post("/api/v1/auth/logout", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 403


def test_app_error_preserva_cabecalhos() -> None:
    from fastapi import FastAPI

    from sysordem_api.errors import AppError, install

    app = FastAPI()
    install(app)

    @app.get("/limite")
    async def limite() -> None:
        raise AppError(429, "tentativas_demais", "x", headers={"Retry-After": "30"})

    with TestClient(app) as c:
        r = c.get("/limite")
    assert r.status_code == 429 and r.headers["Retry-After"] == "30"
