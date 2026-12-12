"""Rotinas do sistema, rodadas pelo worker (ADR-0024).

Cada rotina percorre as empresas uma por uma, com o RLS da empresa ligado, como a API faz.
Uma empresa com erro não impede as outras; o log registra só códigos e o tipo do erro.
"""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sysordem_api.db import set_rls_context
from sysordem_api.orders import service as orders
from sysordem_api.stock import service as stock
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
