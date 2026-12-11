"""Limite de tentativas de login no Redis (spec 11: proteção contra força bruta).

Cada tentativa é contada de forma ATÔMICA antes de verificar a senha (INCR + EXPIRE NX numa
transação): uma rajada de logins simultâneos não passa todos com o contador ainda em zero.
O contador do e-mail zera no login certo. A chave do e-mail usa hash: o e-mail (dado pessoal)
não fica legível no Redis.
"""

import hashlib

from redis.asyncio import Redis


def _email_key(email: str) -> str:
    return "rl:login:e:" + hashlib.sha256(email.encode()).hexdigest()[:32]


def _ip_key(ip: str) -> str:
    return "rl:login:ip:" + ip


class LoginLimiter:
    def __init__(self, redis: Redis, window_s: int, max_email: int, max_ip: int) -> None:
        self._r = redis
        self._window = window_s
        self._max_email = max_email
        self._max_ip = max_ip

    async def attempt(self, email: str, ip: str) -> int:
        """Registra a tentativa. 0 se pode verificar a senha; senão, segundos até liberar."""
        ek, ik = _email_key(email), _ip_key(ip)
        async with self._r.pipeline(transaction=True) as pipe:
            pipe.incr(ek)
            pipe.expire(ek, self._window, nx=True)
            pipe.incr(ik)
            pipe.expire(ik, self._window, nx=True)
            pipe.ttl(ek)
            pipe.ttl(ik)
            e_count, _, i_count, _, e_ttl, i_ttl = await pipe.execute()
        wait = 0
        if int(e_count) > self._max_email:
            wait = max(wait, int(e_ttl) if int(e_ttl) > 0 else self._window)
        if int(i_count) > self._max_ip:
            wait = max(wait, int(i_ttl) if int(i_ttl) > 0 else self._window)
        return wait

    async def reset_email(self, email: str) -> None:
        await self._r.delete(_email_key(email))
