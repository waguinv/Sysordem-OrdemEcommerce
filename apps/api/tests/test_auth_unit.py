"""Regras de configuração e senha que não precisam de banco."""

import asyncio

import pytest
from pydantic import ValidationError

from sysordem_api.auth import passwords
from sysordem_api.config import Settings

URLS = {"database_url": "postgresql://u:p@h/db", "redis_url": "redis://h:6379/0"}


def test_cookie_host_exige_secure() -> None:
    with pytest.raises(ValidationError):
        Settings(**URLS, cookie_secure=False)  # type: ignore[arg-type]


def test_producao_exige_cookie_secure() -> None:
    with pytest.raises(ValidationError):
        Settings(**URLS, env="production", cookie_secure=False, cookie_name="x")  # type: ignore[arg-type]


def test_padrao_e_seguro() -> None:
    s = Settings(**URLS)  # type: ignore[arg-type]
    assert s.cookie_secure and s.cookie_name.startswith("__Host-")


def test_senha_curta_recusada() -> None:
    with pytest.raises(ValueError, match="pelo menos"):
        passwords.hash_password("curta")


def test_hash_argon2id_e_verificacao() -> None:
    h = passwords.hash_password("senha-forte-123")
    assert h.startswith("$argon2id$")


def test_verificacao_sem_usuario_nao_valida() -> None:
    ok, novo = asyncio.run(passwords.verify("qualquer-coisa", None))
    assert (ok, novo) == (False, None)
