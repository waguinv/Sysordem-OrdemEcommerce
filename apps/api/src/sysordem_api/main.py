"""Ponto de entrada da API."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI

from sysordem_api import health
from sysordem_api.config import Settings, get_settings


def create_app(
    settings: Settings | None = None,
    checks: dict[str, health.Check] | None = None,
) -> FastAPI:
    """Cria a aplicação.

    `checks` permite aos testes substituir as verificações de prontidão sem banco/Redis reais.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if checks is not None:
            app.state.checks = checks
            app.state.ready_timeout_s = 2.0
            yield
            return

        # Import tardio: o driver do Postgres só é carregado quando há banco de verdade.
        from psycopg_pool import AsyncConnectionPool

        cfg = settings or get_settings()
        pool = AsyncConnectionPool(
            cfg.database_url.get_secret_value(), min_size=1, max_size=10, open=False
        )
        await pool.open()
        cache = redis.from_url(cfg.redis_url.get_secret_value())

        async def check_db() -> None:
            async with pool.connection() as conn:
                await conn.execute("SELECT 1")

        async def check_redis() -> None:
            await cache.ping()

        app.state.db = pool
        app.state.redis = cache
        app.state.checks = {"postgres": check_db, "redis": check_redis}
        app.state.ready_timeout_s = cfg.ready_timeout_s
        try:
            yield
        finally:
            await cache.aclose()
            await pool.close()

    app = FastAPI(title="SysOrdem API", version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    return app


app = create_app()
