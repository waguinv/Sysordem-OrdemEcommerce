"""Rotinas do sistema, rodadas pelo worker (ADR-0024).

Cada rotina percorre as empresas uma por uma, com o RLS da empresa ligado, como a API faz.
Uma empresa com erro não impede as outras; o log registra só códigos e o tipo do erro.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

import httpx2 as httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sysordem_api.automations import service as automations
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.orders import service as orders
from sysordem_api.stock import service as stock
from sysordem_api.support import service as support
from sysordem_api.tenants.models import Tenant

log = logging.getLogger(__name__)


@dataclass
class ExpiryResult:
    tenants: int = 0
    orders: int = 0
    reservations: int = 0
    failures: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.orders or self.reservations or self.failures)


async def tenant_ids(db: AsyncSession) -> list[uuid.UUID]:
    """Lista as empresas pela política `empresas_rotina` (só leitura de `tenants`)."""
    await db.execute(text("SELECT set_config('app.rotina_sistema', 'on', true)"))
    ids = list((await db.scalars(select(Tenant.id).order_by(Tenant.id))).all())
    await db.commit()  # a liberação some com a transação
    return ids


async def expire_due(maker: async_sessionmaker[AsyncSession]) -> ExpiryResult:
    """Cancela pedidos vencidos (liberando a reserva e o Pix pendente) e marca como vencidas
    as reservas que passaram da validade, em todas as empresas."""
    async with maker() as db:
        ids = await tenant_ids(db)
    result = ExpiryResult(tenants=len(ids))
    for tenant_id in ids:
        async with maker() as db:
            await set_rls_context(db, None, tenant_id)
            try:
                result.orders += await orders.expire_due(db, tenant_id)
                result.reservations += await stock.expire_due(db, tenant_id)
                await db.commit()
            except Exception as e:  # uma empresa não pode parar as outras
                await db.rollback()
                result.failures += 1
                log.error("vencimentos: empresa %s falhou (%s)", tenant_id, type(e).__name__)
    return result


@dataclass
class AutomationRunResult:
    tenants: int = 0
    queued: int = 0
    delivered: int = 0
    retried: int = 0
    failed: int = 0
    errors: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.queued or self.delivered or self.retried or self.failed or self.errors)


async def run_automations(
    maker: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    platform: automations.Platform,
    now: datetime | None = None,
) -> AutomationRunResult:
    """Estoque baixo, resumo do dia e entrega da caixa de saída, empresa por empresa
    (ADR-0036). No máximo `automations.BATCH` entregas por rodada, somando as empresas."""
    now = now or utcnow()
    async with maker() as db:
        ids = await tenant_ids(db)
    result = AutomationRunResult(tenants=len(ids))
    for tenant_id in ids:
        budget = automations.BATCH - result.delivered - result.retried - result.failed
        async with maker() as db:
            await set_rls_context(db, None, tenant_id)
            try:
                if platform.ready:  # sem n8n não há para quem avisar
                    result.queued += await automations.low_stock(db, tenant_id, now)
                    result.queued += int(await automations.daily_summary(db, tenant_id, now))
                if budget > 0:
                    d = await automations.deliver_due(db, tenant_id, http, platform, now, budget)
                    result.delivered += d.delivered
                    result.retried += d.retried
                    result.failed += d.failed
                await automations.cleanup(db, tenant_id, now)
                await db.commit()
            except Exception as e:  # uma empresa não pode parar as outras
                await db.rollback()
                result.errors += 1
                log.error("automações: empresa %s falhou (%s)", tenant_id, type(e).__name__)
    return result


@dataclass
class SupportRunResult:
    tenants: int = 0
    sent: int = 0
    retried: int = 0
    failed: int = 0
    errors: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.sent or self.retried or self.failed or self.errors)


async def run_support(
    maker: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    central: support.Central,
    now: datetime | None = None,
) -> SupportRunResult:
    """Envia os chamados pendentes à SysOrdem Central, empresa por empresa (ADR-0037).
    No máximo `support.BATCH` envios por rodada, somando as empresas."""
    if not central.ready:
        return SupportRunResult()
    now = now or utcnow()
    async with maker() as db:
        ids = await tenant_ids(db)
    result = SupportRunResult(tenants=len(ids))
    for tenant_id in ids:
        budget = support.BATCH - result.sent - result.retried - result.failed
        if budget <= 0:
            break
        async with maker() as db:
            await set_rls_context(db, None, tenant_id)
            try:
                d = await support.deliver_due(db, tenant_id, http, central, now, budget)
                await db.commit()
                result.sent += d.sent
                result.retried += d.retried
                result.failed += d.failed
            except Exception as e:  # uma empresa não pode parar as outras
                await db.rollback()
                result.errors += 1
                log.error("suporte: empresa %s falhou (%s)", tenant_id, type(e).__name__)
    return result
