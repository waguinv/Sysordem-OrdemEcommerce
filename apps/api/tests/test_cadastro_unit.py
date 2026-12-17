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


def test_telas_do_app_web_sao_enderecos_reservados() -> None:
    """Uma loja com o endereço de uma tela (ex.: /entrar) esconderia a tela ou a loja."""
    from pathlib import Path

    from sysordem_api.tenants.schemas import RESERVED_SLUGS

    telas = Path(__file__).resolve().parents[2] / "web" / "src" / "app"
    if not telas.is_dir():
        pytest.skip("app web fora desta cópia")
    # "(grupo)" e "_privada" não viram endereço; "[loja]" é o próprio endereço de cada loja.
    pastas = {
        p.name for p in telas.iterdir() if p.is_dir() and not p.name.startswith(("(", "_", "["))
    }
    assert pastas, "nenhuma tela encontrada"
    assert pastas <= RESERVED_SLUGS, f"telas sem reserva: {sorted(pastas - RESERVED_SLUGS)}"
