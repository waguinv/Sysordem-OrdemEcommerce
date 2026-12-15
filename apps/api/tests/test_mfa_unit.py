"""Verificação em duas etapas (FND-003, ADR-0039): formatos do contrato, sem banco."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from sysordem_api.auth import mfa
from sysordem_api.auth.schemas import MfaCodeRequest, MfaVerifyRequest
from sysordem_api.errors import AppError
from sysordem_api.main import app
from sysordem_api.tenants.deps import SENSITIVE, require_permission
from sysordem_api.tenants.permissions import Permission, permissions_for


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


# ---------- regras puras (ADR-0039) ----------

RFC_SECRET = b"12345678901234567890"  # vetor de teste do RFC 6238 (SHA-1)


@pytest.mark.parametrize(
    ("ts", "esperado"), [(59, "287082"), (1111111109, "081804"), (1234567890, "005924")]
)
def test_totp_bate_com_o_rfc_6238(ts: int, esperado: str) -> None:
    assert mfa.totp(RFC_SECRET, ts // 30) == esperado


def _em(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, UTC)


def test_aceita_o_periodo_vizinho_e_recusa_mais_longe() -> None:
    agora = 1_800_000_000
    passo = agora // 30
    for delta in (-1, 0, 1):
        codigo = mfa.totp(RFC_SECRET, passo + delta)
        assert mfa.match_totp(RFC_SECRET, codigo, _em(agora), None) == passo + delta
    for delta in (-2, 2):
        codigo = mfa.totp(RFC_SECRET, passo + delta)
        assert mfa.match_totp(RFC_SECRET, codigo, _em(agora), None) is None


def test_codigo_ja_usado_nao_vale_de_novo() -> None:
    agora = 1_800_000_000
    passo = agora // 30
    codigo = mfa.totp(RFC_SECRET, passo)
    assert mfa.match_totp(RFC_SECRET, codigo, _em(agora), passo - 1) == passo
    assert mfa.match_totp(RFC_SECRET, codigo, _em(agora), passo) is None


def test_codigos_de_recuperacao() -> None:
    codigos = mfa.new_recovery_codes()
    assert len(codigos) == 10 and len(set(codigos)) == 10
    for c in codigos:
        assert len(c) == 11 and c[5] == "-"
        assert set(c.replace("-", "")) <= set(mfa.RECOVERY_ALPHABET)
        MfaCodeRequest(code=c)  # o formato passa na validação da API
    c = codigos[0]
    assert mfa.recovery_hash(c) == mfa.recovery_hash(c.lower().replace("-", ""))
    assert not mfa.is_totp_code(c)
    assert mfa.is_totp_code("123456")


def test_endereco_otpauth() -> None:
    uri = mfa.otpauth_uri(RFC_SECRET, "Ordem+ E-commerce", "ana@exemplo.com")
    assert uri.startswith("otpauth://totp/Ordem%2B%20E-commerce:ana@exemplo.com?")
    assert f"secret={mfa.b32(RFC_SECRET)}" in uri
    assert "issuer=Ordem%2B%20E-commerce" in uri
    assert "digits=6" in uri and "period=30" in uri


def test_desafio_guardado_so_como_hash() -> None:
    assert "abc" not in mfa.challenge_key("abc")
    assert mfa.challenge_key("abc") != mfa.challenge_key("abd")


def test_acoes_sensiveis() -> None:
    assert {
        Permission.PAGAMENTOS_CONFIGURAR,
        Permission.MEMBROS_GERENCIAR,
        Permission.CLIENTES_ANONIMIZAR,
    } == set(SENSITIVE)


def _ctx(role: str, enabled: bool, verified: bool) -> Any:
    return SimpleNamespace(
        permissions=permissions_for(role), mfa_enabled=enabled, mfa_verified=verified
    )


def _req(exigir: bool = True) -> Any:
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(settings=SimpleNamespace(mfa_required_for_sensitive=exigir))
        )
    )


def _codigo(check: Any, ctx: Any, req: Any) -> str | None:
    try:
        asyncio.run(check(ctx, req))
    except AppError as e:
        return f"{e.code}:{(e.details or {}).get('acao', '')}"
    return None


def test_regra_das_acoes_sensiveis() -> None:
    gerenciar = require_permission(Permission.MEMBROS_GERENCIAR)
    ver = require_permission(Permission.MEMBROS_VER)
    assert _codigo(gerenciar, _ctx("dono", False, False), _req()) == "mfa_obrigatorio:ativar"
    assert _codigo(gerenciar, _ctx("dono", True, False), _req()) == "mfa_obrigatorio:entrar_de_novo"
    assert _codigo(gerenciar, _ctx("dono", True, True), _req()) is None
    assert _codigo(gerenciar, _ctx("equipe", True, True), _req()) == "sem_permissao:"
    assert _codigo(ver, _ctx("dono", False, False), _req()) is None  # não sensível
    assert _codigo(gerenciar, _ctx("dono", False, False), _req(exigir=False)) is None
