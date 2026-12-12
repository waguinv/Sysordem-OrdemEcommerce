"""Worker sem banco: a trava no Redis garante uma rodada por intervalo (ADR-0024)."""

import asyncio
from typing import Any

import pytest

from sysordem_api import jobs, worker


class FakeRedis:
    """`SET NX EX` em memória (o tempo não passa durante o teste)."""

    def __init__(self) -> None:
        self.keys: dict[str, tuple[str, int]] = {}

    async def set(self, key: str, value: str, *, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.keys:
            return False
        self.keys[key] = (value, ex or 0)
        return True


def test_uma_rodada_por_intervalo_mesmo_com_dois_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    rodadas: list[int] = []

    async def fake_expire(maker: Any) -> jobs.ExpiryResult:
        rodadas.append(1)
        return jobs.ExpiryResult(tenants=2, orders=1)

    monkeypatch.setattr(jobs, "expire_due", fake_expire)
    redis = FakeRedis()

    async def go() -> list[jobs.ExpiryResult | None]:
        a = await worker.tick(None, redis, 60)  # type: ignore[arg-type]
        b = await worker.tick(None, redis, 60)  # type: ignore[arg-type]  # outro worker
        return [a, b]

    primeiro, segundo = asyncio.run(go())
    assert primeiro is not None and primeiro.orders == 1
    assert segundo is None
    assert rodadas == [1]
    assert redis.keys[worker.LOCK_KEY][1] == 59  # vence um pouco antes do próximo intervalo


def test_resultado_so_muda_quando_ha_trabalho() -> None:
    assert not jobs.ExpiryResult(tenants=5).changed
    assert jobs.ExpiryResult(tenants=5, reservations=1).changed
    assert jobs.ExpiryResult(tenants=5, failures=1).changed
