"""Worker: roda as rotinas do sistema a cada intervalo (ADR-0024).

  uv run python -m sysordem_api.worker

Mesmo código e mesma configuração da API (`API_DATABASE_URL`, `API_REDIS_URL`). Pode haver
mais de um worker no ar: uma trava no Redis garante uma rodada por intervalo.
"""

import asyncio
import contextlib
import logging
import os
import signal

import httpx2 as httpx
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sysordem_api import jobs
from sysordem_api.automations import service as automations
from sysordem_api.config import Settings, get_settings
from sysordem_api.db import make_engine, make_sessionmaker
from sysordem_api.observability import configure_logging
from sysordem_api.support import service as support

log = logging.getLogger("sysordem_api.worker")

LOCK_KEY = "worker:vencimentos"
AUTOMATIONS_LOCK_KEY = "worker:automacoes"
SUPPORT_LOCK_KEY = "worker:suporte"


async def tick(
    maker: async_sessionmaker[AsyncSession], redis: Redis, interval_s: int
) -> jobs.ExpiryResult | None:
    """Uma rodada. Devolve `None` se outro worker já rodou neste intervalo.

    A trava não é solta no fim: ela marca "já rodou" até vencer, então dois workers nunca
    rodam a mesma rotina no mesmo intervalo."""
    if not await redis.set(LOCK_KEY, "1", nx=True, ex=max(interval_s - 1, 1)):
        return None
    return await jobs.expire_due(maker)


async def automations_tick(
    maker: async_sessionmaker[AsyncSession],
    redis: Redis,
    interval_s: int,
    http: httpx.AsyncClient,
    platform: automations.Platform,
) -> jobs.AutomationRunResult | None:
    """Uma rodada das automações (ADR-0036), com trava própria: uma entrega lenta não
    atrasa a rotina de vencimentos de outro worker."""
    if not await redis.set(AUTOMATIONS_LOCK_KEY, "1", nx=True, ex=max(interval_s - 1, 1)):
        return None
    return await jobs.run_automations(maker, http, platform)


async def support_tick(
    maker: async_sessionmaker[AsyncSession],
    redis: Redis,
    interval_s: int,
    http: httpx.AsyncClient,
    central: support.Central,
) -> jobs.SupportRunResult | None:
    """Uma rodada de envio dos chamados à SysOrdem Central (ADR-0037), com trava própria."""
    if not central.ready:
        return None
    if not await redis.set(SUPPORT_LOCK_KEY, "1", nx=True, ex=max(interval_s - 1, 1)):
        return None
    return await jobs.run_support(maker, http, central)


def platform(cfg: Settings) -> automations.Platform:
    secret = cfg.automation_secret.get_secret_value() if cfg.automation_secret else None
    return automations.Platform(cfg.automation_webhook_url, secret)


async def run(cfg: Settings, stop: asyncio.Event) -> None:
    engine = make_engine(cfg.database_url.get_secret_value())
    redis = Redis.from_url(cfg.redis_url.get_secret_value())
    maker = make_sessionmaker(engine)
    http = httpx.AsyncClient()
    n8n = platform(cfg)
    hub = support.central_from(cfg)
    log.info(
        "worker no ar (a cada %ss; automações %s)",
        cfg.worker_interval_s,
        "ligadas" if n8n.ready else "sem n8n",
    )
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
            try:
                aut = await automations_tick(maker, redis, cfg.worker_interval_s, http, n8n)
                if aut is not None and aut.changed:
                    log.info(
                        "automações: %s novos, %s entregues, %s a tentar, %s desistidos, %s falhas",
                        aut.queued,
                        aut.delivered,
                        aut.retried,
                        aut.failed,
                        aut.errors,
                    )
            except Exception as e:
                log.error("worker: automações falharam (%s)", type(e).__name__)
            try:
                sup = await support_tick(maker, redis, cfg.worker_interval_s, http, hub)
                if sup is not None and sup.changed:
                    log.info(
                        "suporte: %s enviados, %s a tentar, %s recusados, %s falhas",
                        sup.sent,
                        sup.retried,
                        sup.failed,
                        sup.errors,
                    )
            except Exception as e:
                log.error("worker: envio ao suporte falhou (%s)", type(e).__name__)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), cfg.worker_interval_s)
    finally:
        await http.aclose()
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
    if os.environ.get("API_ENV") in ("staging", "production"):
        configure_logging()  # mesmo formato JSON da API (SEC-001)
    else:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_main())


if __name__ == "__main__":
    main()
