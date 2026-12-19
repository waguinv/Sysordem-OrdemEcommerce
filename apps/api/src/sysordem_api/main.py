"""Ponto de entrada da API."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from sqlalchemy import text
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from sysordem_api import errors, health, mailer, storage
from sysordem_api.access.router import router as access_router
from sysordem_api.ai import provider as ai_provider
from sysordem_api.ai.router import router as ai_router
from sysordem_api.auth.mfa_router import router as mfa_router
from sysordem_api.auth.router import router as auth_router
from sysordem_api.automations.router import router as automations_router
from sysordem_api.brand.router import router as brand_router
from sysordem_api.catalog.router import router as catalog_router
from sysordem_api.config import Settings, get_settings
from sysordem_api.dashboard.router import router as dashboard_router
from sysordem_api.db import make_engine, make_sessionmaker
from sysordem_api.finance.router import router as finance_router
from sysordem_api.fulfillment.router import router as fulfillment_router
from sysordem_api.messaging.router import router as messaging_router
from sysordem_api.observability import AccessLog, configure_logging
from sysordem_api.orders.router import router as orders_router
from sysordem_api.parties.router import router as parties_router
from sysordem_api.payments import registry as payments_registry
from sysordem_api.payments.router import router as payments_router
from sysordem_api.plans.central import CentralError, central_error_handler
from sysordem_api.plans.central import router as central_router
from sysordem_api.plans.router import router as plans_router
from sysordem_api.pos.router import router as pos_router
from sysordem_api.pricing.router import router as pricing_router
from sysordem_api.shipping import registry as shipping_registry
from sysordem_api.shipping.delivery_router import router as delivery_router
from sysordem_api.shipping.router import router as shipping_router
from sysordem_api.stock.router import router as stock_router
from sysordem_api.storefront.router import router as storefront_router
from sysordem_api.support import remote as remote_support
from sysordem_api.support.router import router as support_router
from sysordem_api.tenants.router import router as tenants_router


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

        cfg = settings or get_settings()
        engine = make_engine(cfg.database_url.get_secret_value())
        cache = redis.from_url(cfg.redis_url.get_secret_value())

        async def check_db() -> None:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))

        async def check_redis() -> None:
            await cache.ping()

        async def check_rls() -> None:
            # ADR-0016 §1: como superusuário, BYPASSRLS ou dono das tabelas (que pode desligar
            # o RLS), as políticas não protegem nada.
            async with engine.connect() as conn:
                bypass = await conn.scalar(
                    text(
                        "SELECT rolsuper OR rolbypassrls OR EXISTS ("
                        " SELECT 1 FROM pg_tables"
                        " WHERE schemaname = 'public' AND tableowner = current_user)"
                        " FROM pg_roles WHERE rolname = current_user"
                    )
                )
            if bypass:
                raise PermissionError("papel do banco ignora RLS")

        app.state.settings = cfg
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        app.state.redis = cache
        app.state.payments = payments_registry.build(cfg)
        app.state.shipping = shipping_registry.build(cfg)
        app.state.storage = storage.build(cfg)
        app.state.mailer = mailer.build(cfg)
        app.state.remote_support = remote_support.from_settings(cfg)
        app.state.ai = ai_provider.build(cfg)
        app.state.checks = {"postgres": check_db, "redis": check_redis, "rls": check_rls}
        app.state.ready_timeout_s = cfg.ready_timeout_s
        try:
            yield
        finally:
            if app.state.payments is not None:
                for provider in app.state.payments.providers.values():
                    await provider.aclose()
            if app.state.shipping is not None:
                for shipper in app.state.shipping.providers.values():
                    await shipper.aclose()
            if app.state.ai is not None:
                await app.state.ai.aclose()
            await cache.aclose()
            await engine.dispose()

    # Documentação interativa só fora de produção (spec 06: OpenAPI em ambiente protegido).
    env = settings.env if settings else os.environ.get("API_ENV", "local")
    show_docs = env != "production"
    if env in ("staging", "production"):
        configure_logging()  # JSON na saída padrão (os testes e o uso local ficam como estão)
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
    # IP real do cliente atrás do app web (ADR-0015 §1). O uvicorn roda com --no-proxy-headers
    # para esta ser a única fonte da regra.
    trusted = settings.trusted_proxies if settings else os.environ.get("API_TRUSTED_PROXIES")
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted or "127.0.0.1")
    # Registro de acesso sem dado pessoal (SEC-001); por fora de tudo, para medir o tempo total.
    app.add_middleware(AccessLog)
    app.include_router(health.router)  # /health fica fora da versão, para orquestradores
    app.include_router(api_v1())
    # Administração pela Central (ADR-0040): fora de /api/v1 e do contrato público.
    app.include_router(central_router)
    app.add_exception_handler(CentralError, central_error_handler)
    return app


def api_v1() -> APIRouter:
    """Rotas de negócio, sempre sob /api/v1 (spec 06). Módulos entram aqui."""
    router = APIRouter(prefix="/api/v1")
    router.include_router(auth_router)
    router.include_router(mfa_router)
    router.include_router(tenants_router)
    router.include_router(catalog_router)
    router.include_router(stock_router)
    router.include_router(pricing_router)
    router.include_router(parties_router)
    router.include_router(orders_router)
    router.include_router(payments_router)
    router.include_router(shipping_router)
    router.include_router(delivery_router)
    router.include_router(pos_router)
    router.include_router(finance_router)
    router.include_router(automations_router)
    router.include_router(support_router)
    router.include_router(plans_router)
    router.include_router(ai_router)
    router.include_router(dashboard_router)
    router.include_router(brand_router)
    router.include_router(messaging_router)
    router.include_router(access_router)
    router.include_router(fulfillment_router)
    router.include_router(storefront_router)
    return router


def operation_id(route: APIRoute) -> str:
    """operationId `<tag>_<função>`: nomes limpos no cliente TypeScript gerado (ADR-0015 §8)."""
    return f"{route.tags[0]}_{route.name}" if route.tags else route.name


app = create_app()
