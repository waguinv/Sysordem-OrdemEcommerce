"""Limite de tentativas de login no Redis (spec 11: proteção contra força bruta).

Conta falhas por e-mail e por IP numa janela fixa. A chave do e-mail usa hash:
o e-mail (dado pessoal) não fica legível no Redis.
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

    async def blocked_for(self, email: str, ip: str) -> int:
        """0 se pode tentar; senão, segundos até liberar."""
        keys = [(_email_key(email), self._max_email), (_ip_key(ip), self._max_ip)]
        wait = 0
        for key, limit in keys:
            count = await self._r.get(key)
            if count is not None and int(count) >= limit:
                ttl = await self._r.ttl(key)
                wait = max(wait, ttl if ttl > 0 else self._window)
        return wait

    async def record_failure(self, email: str, ip: str) -> None:
        async with self._r.pipeline(transaction=True) as pipe:
            for key in (_email_key(email), _ip_key(ip)):
                pipe.incr(key)
                pipe.expire(key, self._window, nx=True)
            await pipe.execute()

    async def reset_email(self, email: str) -> None:
        await self._r.delete(_email_key(email))
