"""Registros estruturados sem dado pessoal (SEC-001 parte B), sem banco."""

import json
import logging
import sys

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from sysordem_api import observability
from sysordem_api.observability import AccessLog, JsonFormatter


def _registro(**extra: object) -> logging.LogRecord:
    r = logging.LogRecord("sysordem_api.x", logging.INFO, __file__, 1, "olá %s", ("mundo",), None)
    for k, v in extra.items():
        setattr(r, k, v)
    return r


def test_json_so_com_campos_permitidos() -> None:
    linha = JsonFormatter().format(
        _registro(rota="/a/{id}", status=200, email="ana@exemplo.com", senha="x", ms=3)
    )
    out = json.loads(linha)
    assert (
        out["msg"] == "olá mundo" and out["nivel"] == "INFO" and out["origem"] == "sysordem_api.x"
    )
    assert out["rota"] == "/a/{id}" and out["status"] == 200 and out["ms"] == 3
    assert "email" not in out and "senha" not in out and "ana@" not in linha


def test_json_com_erro_mostra_o_tipo() -> None:
    try:
        raise ValueError("falhou")
    except ValueError:
        r = logging.LogRecord("x", logging.ERROR, __file__, 1, "erro", None, sys.exc_info())
    out = json.loads(JsonFormatter().format(r))
    assert out["erro"] == "ValueError" and "Traceback" in out["pilha"]


@pytest.fixture
def app() -> TestClient:
    a = FastAPI()

    @a.get("/clientes/{cliente_id}")
    async def ver(cliente_id: str) -> dict[str, str]:
        return {"ok": cliente_id}

    @a.get("/quebra")
    async def quebra() -> None:
        raise HTTPException(503)

    @a.get("/health/ready")
    async def saude() -> dict[str, str]:
        return {}

    a.add_middleware(AccessLog)
    return TestClient(a)


def _acessos(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "sysordem_api.acesso"]


def test_acesso_com_rota_modelo_sem_id_nem_consulta(
    app: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="sysordem_api.acesso")
    app.get(
        "/clientes/529.982.247-25?busca=Maria%20Silva", headers={"X-Forwarded-For": "200.1.2.3"}
    )
    (r,) = _acessos(caplog)
    assert (r.metodo, r.rota, r.status, r.levelno) == (  # type: ignore[attr-defined]
        "GET",
        "/clientes/{cliente_id}",
        200,
        logging.INFO,
    )
    linha = JsonFormatter().format(r)
    for dado in ("529", "Maria", "busca", "200.1.2.3"):
        assert dado not in linha


def test_acesso_erros_e_saude(app: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="sysordem_api.acesso")
    app.get("/health/ready")  # checagem de saúde que passa: não registra
    app.get("/quebra")
    app.get("/nao-existe/123")
    rs = _acessos(caplog)
    assert [(r.rota, r.status) for r in rs] == [  # type: ignore[attr-defined]
        ("/quebra", 503),
        ("(sem rota)", 404),
    ]
    assert rs[0].levelno == logging.WARNING  # 5xx vira aviso


def test_configurar_e_idempotente() -> None:
    raiz = logging.getLogger()
    antes = (list(raiz.handlers), raiz.level, logging.getLogger("uvicorn.access").disabled)
    try:
        observability.configure_logging()
        observability.configure_logging()
        assert len(raiz.handlers) == 1
        assert isinstance(raiz.handlers[0].formatter, JsonFormatter)
        assert logging.getLogger("uvicorn.access").disabled
    finally:
        raiz.handlers = antes[0]
        raiz.setLevel(antes[1])
        logging.getLogger("uvicorn.access").disabled = antes[2]
