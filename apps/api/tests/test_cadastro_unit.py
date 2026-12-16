"""Contrato do cadastro aberto (SUB-001, ADR-0043), sem banco."""

import pytest
from pydantic import ValidationError

from sysordem_api.access.schemas import SignupIn
from sysordem_api.main import app


def test_rota_no_contrato() -> None:
    op = app.openapi()["paths"]["/api/v1/auth/signup"]["post"]
    assert "201" in op["responses"]
    for codigo in ("403", "409", "429", "503"):
        assert codigo in op["responses"]


def test_senha_curta_recusada() -> None:
    with pytest.raises(ValidationError):
        SignupIn(name="Ana", email="ana@exemplo.com.br", password="curta")


def test_nome_obrigatorio() -> None:
    with pytest.raises(ValidationError):
        SignupIn(name="", email="ana@exemplo.com.br", password="senha-de-teste-123")


def test_formato_valido() -> None:
    s = SignupIn(name="Ana", email="ana@exemplo.com.br", password="senha-de-teste-123")
    assert s.email == "ana@exemplo.com.br"
