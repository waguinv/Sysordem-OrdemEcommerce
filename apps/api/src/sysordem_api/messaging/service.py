"""Regras das mensagens por WhatsApp (MSG-001, ADR-0027)."""

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.brand.models import BrandVersion
from sysordem_api.db import utcnow
from sysordem_api.messaging.models import MessagingSettings
from sysordem_api.messaging.provider import provider_for
from sysordem_api.messaging.schemas import (
    MessagingSettingsOut,
    MessagingSettingsUpdate,
    WhatsappMessageOut,
)
from sysordem_api.messaging.templates import order_message
from sysordem_api.orders import service as orders
from sysordem_api.tenants.models import Tenant


class MessagingError(Exception):
    """Regra violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _out(row: MessagingSettings | None) -> MessagingSettingsOut:
    return MessagingSettingsOut(
        whatsapp_number=row.whatsapp_number if row else None,
        mode="link",
        official_api_available=False,
    )


async def _row(db: AsyncSession, tenant_id: uuid.UUID) -> MessagingSettings | None:
    found: MessagingSettings | None = await db.scalar(
        select(MessagingSettings).where(MessagingSettings.tenant_id == tenant_id)
    )
    return found


async def get_settings(db: AsyncSession, tenant_id: uuid.UUID) -> MessagingSettingsOut:
    return _out(await _row(db, tenant_id))


async def update_settings(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: MessagingSettingsUpdate
) -> MessagingSettingsOut:
    if "whatsapp_number" in body.model_fields_set:
        number = body.whatsapp_number
        values = {"whatsapp_number": number, "updated_at": utcnow(), "updated_by": actor.user_id}
        await db.execute(
            pg_insert(MessagingSettings)
            .values(tenant_id=tenant_id, mode="link", **values)
            .on_conflict_do_update(index_elements=[MessagingSettings.tenant_id], set_=values)
        )
        # O número em si não vai para a auditoria: basta saber que mudou.
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.MENSAGENS_CONFIG_ALTERADA,
            entity_type="configuracao_mensagens",
            entity_id=tenant_id,
            changes={"whatsapp_number": "alterado" if number else "removido"},
        )
        await db.commit()
    return await get_settings(db, tenant_id)


async def store_name(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    """Nome da marca publicada; sem marca publicada, o nome da empresa."""
    settings = await db.scalar(
        select(BrandVersion.settings)
        .where(BrandVersion.tenant_id == tenant_id)
        .order_by(BrandVersion.version.desc())
        .limit(1)
    )
    if settings and settings.get("display_name"):
        return str(settings["display_name"])
    name = await db.scalar(select(Tenant.name).where(Tenant.id == tenant_id))
    return name or ""


async def order_whatsapp(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID
) -> WhatsappMessageOut:
    try:
        order = await orders.get_order(db, tenant_id, order_id, show_document=False)
    except orders.OrderError as e:
        raise MessagingError(e.code) from None
    if order.customer is None or not order.customer.phone:
        raise MessagingError("cliente_sem_telefone")
    row = await _row(db, tenant_id)
    text = order_message(order, await store_name(db, tenant_id))
    return provider_for(row.mode if row else "link").compose(order.customer.phone, text)
