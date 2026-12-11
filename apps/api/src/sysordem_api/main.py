"""Ponto de entrada da API."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from sysordem_api import errors, health
from sysordem_api.auth.router import router as auth_router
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

    # Documentação interativa só fora de produção (spec 06: OpenAPI em ambiente protegido).
    env = settings.env if settings else os.environ.get("API_ENV", "local")
    show_docs = env != "production"
    app = FastAPI(
        title="SysOrdem API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if show_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if show_docs else None,
        generate_unique_id_function=operation_id,
    )
    errors.install(app)
    app.include_router(health.router)  # /health fica fora da versão, para orquestradores
    app.include_router(api_v1())
    return app


def api_v1() -> APIRouter:
    """Rotas de negócio, sempre sob /api/v1 (spec 06). Módulos entram aqui."""
    router = APIRouter(prefix="/api/v1")
    router.include_router(auth_router)
    return router


def operation_id(route: APIRoute) -> str:
    """operationId `<tag>_<função>`: nomes limpos no cliente TypeScript gerado (ADR-0015 §8)."""
    return f"{route.tags[0]}_{route.name}" if route.tags else route.name


app = create_app()
