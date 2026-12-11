"""Senhas com Argon2id (spec 11). O cálculo é pesado: roda fora do loop assíncrono."""

from functools import lru_cache

from pwdlib import PasswordHash
from starlette.concurrency import run_in_threadpool

MIN_PASSWORD_LENGTH = 10

_hasher = PasswordHash.recommended()


@lru_cache
def _dummy_hash() -> str:
    # Usado quando o e-mail não existe, para o tempo de resposta não revelar isso.
    return _hasher.hash("senha-ficticia-para-tempo-constante")


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"a senha precisa ter pelo menos {MIN_PASSWORD_LENGTH} caracteres")
    return _hasher.hash(password)


async def verify(password: str, stored_hash: str | None) -> tuple[bool, str | None]:
    """Retorna (válida, novo_hash). novo_hash vem quando os parâmetros do Argon2 mudaram."""
    if stored_hash is None:
        await run_in_threadpool(_hasher.verify, password, _dummy_hash())
        return False, None
    return await run_in_threadpool(_hasher.verify_and_update, password, stored_hash)
