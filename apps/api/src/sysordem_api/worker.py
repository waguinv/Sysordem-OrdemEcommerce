"""Worker: roda as rotinas do sistema a cada intervalo (ADR-0024).

  uv run python -m sysordem_api.worker

Mesmo código e mesma configuração da API (`API_DATABASE_URL`, `API_REDIS_URL`). Pode haver
mais de um worker no ar: uma trava no Redis garante uma rodada por intervalo.
"""

import asyncio
import contextlib
import logging
import signal

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sysordem_api import jobs
from sysordem_api.config import Settings, get_settings
from sysordem_api.db import make_engine, make_sessionmaker

log = logging.getLogger("sysordem_api.worker")

LOCK_KEY = "worker:vencimentos"


async def tick(
    maker: async_sessionmaker[AsyncSession], redis: Redis, interval_s: int
) -> jobs.ExpiryResult | None:
    """Uma rodada. Devolve `None` se outro worker já rodou neste intervalo.

    A trava não é solta no fim: ela marca "já rodou" até vencer, então dois workers nunca
    rodam a mesma rotina no mesmo intervalo."""
    if not await redis.set(LOCK_KEY, "1", nx=True, ex=max(interval_s - 1, 1)):
        return None
    return await jobs.expire_due(maker)


async def run(cfg: Settings, stop: asyncio.Event) -> None:
    engine = make_engine(cfg.database_url.get_secret_value())
    redis = Redis.from_url(cfg.redis_url.get_secret_value())
    maker = make_sessionmaker(engine)
    log.info("worker no ar (a cada %ss)", cfg.worker_interval_s)
    try:
        while not stop.is_set():
            try:
                result = await tick(maker, redis, cfg.worker_interval_s)
                if result is not None and result.changed:
                    log.info(
                        "vencimentos: %s pedidos, %s reservas, %s falhas (%s empresas)",
                        result.orders,
                        result.reservations,
                        result.failures,
                        result.tenants,
                    )
            except Exception as e:  # banco ou Redis fora: tenta na próxima
                log.error("worker: rodada falhou (%s)", type(e).__name__)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), cfg.worker_interval_s)
    finally:
        await redis.aclose()
        await engine.dispose()
        log.info("worker parado")


async def _main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):  # Windows não tem add_signal_handler
            loop.add_signal_handler(sig, stop.set)
    await run(get_settings(), stop)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_main())


if __name__ == "__main__":
    main()
