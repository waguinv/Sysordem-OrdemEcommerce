"""Verificação em duas etapas (FND-003, ADR-0039): formatos do contrato, sem banco."""

import pytest
from pydantic import ValidationError

from sysordem_api.auth.schemas import MfaCodeRequest, MfaVerifyRequest
from sysordem_api.main import app


@pytest.mark.parametrize("code", ["123456", "000000", "ABCDE-FGH23", "abcdefgh23", "K7M2P-Q9R4T"])
def test_codigo_aceito(code: str) -> None:
    assert MfaCodeRequest(code=code).code == code


@pytest.mark.parametrize(
    "code", ["12345", "1234567", "12 3456", "ABCD-EFGH", "ABCDE_FGHIJ", "", "a" * 40]
)
def test_codigo_recusado(code: str) -> None:
    with pytest.raises(ValidationError):
        MfaCodeRequest(code=code)


def test_desafio_curto_e_recusado() -> None:
    with pytest.raises(ValidationError):
        MfaVerifyRequest(challenge="curto", code="123456")
    assert MfaVerifyRequest(challenge="x" * 43, code="123456").challenge == "x" * 43


def test_contrato_tem_as_rotas_e_o_202_do_login() -> None:
    spec = app.openapi()
    paths = spec["paths"]
    for path, method in [
        ("/api/v1/auth/mfa/verify", "post"),
        ("/api/v1/me/mfa", "get"),
        ("/api/v1/me/mfa/setup", "post"),
        ("/api/v1/me/mfa/confirm", "post"),
        ("/api/v1/me/mfa/recovery-codes", "post"),
        ("/api/v1/me/mfa/disable", "post"),
    ]:
        assert method in paths[path], path
    login = paths["/api/v1/auth/login"]["post"]["responses"]
    assert login["202"]["content"]["application/json"]["schema"]["$ref"].endswith("MfaChallengeOut")
    assert "200" in login


def test_setup_nao_tem_campo_de_entrada() -> None:
    """O segredo nasce no servidor: o cliente não escolhe nem envia segredo."""
    setup = app.openapi()["paths"]["/api/v1/me/mfa/setup"]["post"]
    assert "requestBody" not in setup
