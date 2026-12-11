"""Senhas com Argon2id (spec 11). O cálculo é pesado: roda fora do loop assíncrono.

Cada hash usa ~64 MiB (perfil recomendado). Um semáforo limita quantos rodam ao mesmo tempo,
para uma rajada de logins não esgotar a memória do servidor.
"""

import threading
from functools import lru_cache

from pwdlib import PasswordHash
from starlette.concurrency import run_in_threadpool

MIN_PASSWORD_LENGTH = 10
MAX_PARALLEL_HASHES = 4

_hasher = PasswordHash.recommended()
_slots = threading.BoundedSemaphore(MAX_PARALLEL_HASHES)


@lru_cache
def _dummy_hash() -> str:
    # Usado quando o e-mail não existe, para o tempo de resposta não revelar isso.
    return _hasher.hash("senha-ficticia-para-tempo-constante")


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"a senha precisa ter pelo menos {MIN_PASSWORD_LENGTH} caracteres")
    with _slots:
        return _hasher.hash(password)


def _verify_sync(password: str, stored_hash: str | None) -> tuple[bool, str | None]:
    with _slots:
        if stored_hash is None:
            _hasher.verify(password, _dummy_hash())
            return False, None
        return _hasher.verify_and_update(password, stored_hash)


async def verify(password: str, stored_hash: str | None) -> tuple[bool, str | None]:
    """Retorna (válida, novo_hash). novo_hash vem quando os parâmetros do Argon2 mudaram."""
    return await run_in_threadpool(_verify_sync, password, stored_hash)
