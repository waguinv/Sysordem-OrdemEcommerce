"""Frete, parte A: conta do provedor, origem e cotação (SHP-001, ADR-0032).

Mesmo desenho da conta de pagamento (ADR-0023): `state` de uso único no Redis, tokens cifrados
com a chave da plataforma em campo próprio, renovação antes de vencer.
"""

import json
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.fulfillment.models import FulfillmentPackage, FulfillmentTask
from sysordem_api.orders.models import Order
from sysordem_api.payments.crypto import CipherError
from sysordem_api.shipping.models import ShippingAccount, ShippingSettings
from sysordem_api.shipping.provider import (
    Option,
    ProviderAuthError,
    ProviderError,
    ProviderRejected,
    QuoteRequest,
    ShippingProvider,
    Tokens,
    Volume,
)
from sysordem_api.shipping.registry import ShippingRuntime
from sysordem_api.shipping.schemas import (
    QuoteIn,
    QuoteOption,
    QuoteOut,
    ShippingAccountOut,
    ShippingConnectOut,
    ShippingProviderOut,
    ShippingSettingsOut,
    ShippingSettingsUpdate,
)
from sysordem_api.tenants import service as tenants
from sysordem_api.tenants.permissions import Permission, permissions_for

log = logging.getLogger(__name__)

STATE_TTL_S = 600
REFRESH_BEFORE = timedelta(days=7)  # o token do Melhor Envio vale 30 dias
F_ACCESS, F_REFRESH = "frete:access", "frete:refresh"


class ShippingError(Exception):
    def __init__(self, code: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


@dataclass(frozen=True)
class Connection:
    provider: ShippingProvider
    token: str


def _require(runtime: ShippingRuntime | None) -> ShippingRuntime:
    if runtime is None:
        raise ShippingError("frete_indisponivel")
    return runtime


def _state_key(state: str) -> str:
    return f"frete:oauth:{state}"


# ---------- provedores e conta ----------


def list_providers(runtime: ShippingRuntime | None) -> list[ShippingProviderOut]:
    if runtime is None:
        return []
    return [
        ShippingProviderOut(name=p.name, label=p.label, connect_mode=p.connect_mode)
        for p in runtime.providers.values()
    ]


async def _account(db: AsyncSession, tenant_id: uuid.UUID) -> ShippingAccount | None:
    return await db.get(ShippingAccount, tenant_id, populate_existing=True)


async def get_account(
    db: AsyncSession, runtime: ShippingRuntime | None, tenant_id: uuid.UUID
) -> ShippingAccountOut:
    acc = await _account(db, tenant_id)
    return ShippingAccountOut(
        provider=acc.provider if acc else None,
        status=acc.status if acc else "desconectada",  # type: ignore[arg-type]
        account_label=acc.account_label if acc else None,
        live_mode=acc.live_mode if acc else None,
        connected_at=acc.connected_at if acc else None,
        connected_by=acc.connected_by if acc else None,
        configured=runtime is not None,
    )


async def start_connect(
    runtime: ShippingRuntime | None,
    redis: Redis,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    provider_name: str,
) -> ShippingConnectOut:
    rt = _require(runtime)
    provider = rt.get(provider_name)
    if provider is None:
        raise ShippingError("provedor_indisponivel")
    state = secrets.token_urlsafe(32)
    payload = {"tenant_id": str(tenant_id), "user_id": str(user_id), "provider": provider.name}
    await redis.set(_state_key(state), json.dumps(payload), ex=STATE_TTL_S)
    return ShippingConnectOut(authorization_url=provider.authorization_url(state))


def _redirect(rt: ShippingRuntime | None, ok: bool, reason: str | None = None) -> str:
    base = rt.return_url if rt else "/"
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}frete=conectado" if ok else f"{base}{sep}frete=erro&motivo={reason}"


async def finish_connect(
    db: AsyncSession,
    runtime: ShippingRuntime | None,
    redis: Redis,
    provider_name: str,
    session_user_id: uuid.UUID | None,
    *,
    code: str | None,
    state: str | None,
    error: str | None,
    request_id: str | None,
) -> str:
    """Devolve o endereço do painel para onde o navegador volta (sucesso ou motivo)."""
    provider = runtime.get(provider_name) if runtime else None
    if runtime is None or provider is None:
        return _redirect(runtime, False, "provedor_indisponivel")
    if not state:
        return _redirect(runtime, False, "estado_invalido")
    raw = await redis.getdel(_state_key(state))  # uso único
    if raw is None:
        return _redirect(runtime, False, "estado_invalido")
    saved = json.loads(raw)
    if saved.get("provider") != provider.name:
        return _redirect(runtime, False, "estado_invalido")
    if error or not code:
        return _redirect(runtime, False, "autorizacao_negada")
    user_id, tenant_id = uuid.UUID(saved["user_id"]), uuid.UUID(saved["tenant_id"])
    if session_user_id != user_id:
        return _redirect(runtime, False, "sessao_diferente")
    found = await tenants.membership(db, user_id, tenant_id)
    if found is None or Permission.PAGAMENTOS_CONFIGURAR not in permissions_for(found[1]):
        return _redirect(runtime, False, "sem_permissao")
    try:
        tokens = await provider.exchange_code(code)
    except ProviderAuthError:
        return _redirect(runtime, False, "codigo_invalido")
    except ProviderError as e:
        log.warning("%s: conectar falhou (%s)", provider.name, e)
        return _redirect(runtime, False, "provedor_fora_do_ar")
    await set_rls_context(db, user_id, tenant_id)
    actor = Actor(user_id=user_id, origin="api", request_id=request_id)
    await _save_tokens(db, runtime, tenant_id, provider, tokens, connected_by=user_id)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.FRETE_CONTA_CONECTADA,
        entity_type="conta_frete",
        entity_id=tenant_id,
        changes={"provedor": provider.name, "teste": not provider.live_mode},
    )
    await db.commit()
    return _redirect(runtime, True)


async def _save_tokens(
    db: AsyncSession,
    rt: ShippingRuntime,
    tenant_id: uuid.UUID,
    provider: ShippingProvider,
    tokens: Tokens,
    *,
    connected_by: uuid.UUID | None,
) -> ShippingAccount:
    now = utcnow()
    acc = await _account(db, tenant_id)
    if acc is None or connected_by is not None:  # conectar (de novo) troca a conta inteira
        if acc is not None:
            await db.delete(acc)
            await db.flush()
        acc = ShippingAccount(tenant_id=tenant_id, connected_at=now, connected_by=connected_by)
        db.add(acc)
    acc.provider = provider.name
    acc.status = "conectada"
    acc.external_user_id = tokens.external_user_id
    acc.account_label = tokens.account_label or acc.account_label
    acc.live_mode = provider.live_mode
    acc.key_id = rt.cipher.key_id
    acc.access_token_enc = rt.cipher.encrypt(tenant_id, F_ACCESS, tokens.access_token)
    acc.refresh_token_enc = rt.cipher.encrypt(tenant_id, F_REFRESH, tokens.refresh_token)
    acc.token_expires_at = tokens.expires_at
    acc.updated_at = now
    return acc


async def disconnect(db: AsyncSession, tenant_id: uuid.UUID, actor: Actor) -> None:
    acc = await _account(db, tenant_id)
    if acc is None:
        return
    provider_name = acc.provider
    await db.execute(delete(ShippingAccount).where(ShippingAccount.tenant_id == tenant_id))
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.FRETE_CONTA_DESCONECTADA,
        entity_type="conta_frete",
        entity_id=tenant_id,
        changes={"provedor": provider_name},
    )
    await db.commit()


async def _mark_expired(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    await db.rollback()
    acc = await _account(db, tenant_id)
    if acc is not None and acc.status != "expirada":
        acc.status = "expirada"
        acc.updated_at = utcnow()
        await db.commit()


async def _connection(db: AsyncSession, rt: ShippingRuntime, tenant_id: uuid.UUID) -> Connection:
    """Conta pronta para uso; renova o token se vence em menos de 7 dias. Pode fazer commit."""
    acc = await _account(db, tenant_id)
    if acc is None:
        raise ShippingError("conta_nao_conectada")
    provider = rt.get(acc.provider)
    if provider is None:  # a plataforma deixou de oferecer este provedor
        raise ShippingError("frete_indisponivel")
    if acc.status == "expirada":
        raise ShippingError("conta_expirada")
    now = utcnow()
    try:
        if acc.token_expires_at - now > REFRESH_BEFORE:
            return Connection(
                provider, rt.cipher.decrypt(tenant_id, F_ACCESS, acc.access_token_enc)
            )
        refresh = rt.cipher.decrypt(tenant_id, F_REFRESH, acc.refresh_token_enc)
    except CipherError:  # chave trocada sem recifrar: tratar como conta a reconectar
        log.error("frete: token não abre com a chave %s", rt.cipher.key_id)
        await _mark_expired(db, tenant_id)
        raise ShippingError("conta_expirada") from None
    try:
        tokens = await provider.refresh(refresh)
    except ProviderAuthError:
        await _mark_expired(db, tenant_id)
        raise ShippingError("conta_expirada") from None
    except ProviderError:
        if acc.token_expires_at > now:  # ainda vale: renova numa próxima vez
            return Connection(
                provider, rt.cipher.decrypt(tenant_id, F_ACCESS, acc.access_token_enc)
            )
        raise ShippingError("provedor_fora_do_ar") from None
    await _save_tokens(db, rt, tenant_id, provider, tokens, connected_by=None)
    await db.commit()
    return Connection(provider, tokens.access_token)


# ---------- origem ----------


async def get_settings(db: AsyncSession, tenant_id: uuid.UUID) -> ShippingSettingsOut:
    row = await db.get(ShippingSettings, tenant_id, populate_existing=True)
    return ShippingSettingsOut(origin_zip_code=row.origin_zip_code if row else None)


async def update_settings(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: ShippingSettingsUpdate
) -> ShippingSettingsOut:
    row = await db.get(ShippingSettings, tenant_id, with_for_update=True)
    if row is None:
        row = ShippingSettings(tenant_id=tenant_id)
        db.add(row)
    before = row.origin_zip_code
    row.origin_zip_code = body.origin_zip_code
    row.updated_at = utcnow()
    row.updated_by = actor.user_id
    if before != body.origin_zip_code:
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.FRETE_ORIGEM_ALTERADA,
            entity_type="frete",
            entity_id=tenant_id,
            changes={"cep_origem": body.origin_zip_code},
        )
    await db.commit()
    return ShippingSettingsOut(origin_zip_code=body.origin_zip_code)


# ---------- cotação ----------


def sort_options(options: list[Option]) -> list[QuoteOption]:
    """Disponíveis primeiro, do mais barato e mais rápido; depois os que não atendem."""

    def key(o: Option) -> tuple[int, Decimal, int, str]:
        return (o.price is None, o.price or Decimal(0), o.days_max or 0, o.service)

    return [
        QuoteOption(
            service_id=o.service_id,
            service=o.service,
            company=o.company,
            available=o.price is not None,
            price=o.price,
            delivery_days_min=o.days_min,
            delivery_days_max=o.days_max,
            unavailable_reason=o.error if o.price is None else None,
        )
        for o in sorted(options, key=key)
    ]


async def _quote(
    db: AsyncSession,
    runtime: ShippingRuntime | None,
    tenant_id: uuid.UUID,
    to_zip: str,
    volumes: list[Volume],
    declared: Decimal,
) -> QuoteOut:
    rt = _require(runtime)
    origin = (await get_settings(db, tenant_id)).origin_zip_code
    if origin is None:
        raise ShippingError("origem_nao_configurada")
    conn = await _connection(db, rt, tenant_id)
    req = QuoteRequest(
        from_zip=origin, to_zip=to_zip, volumes=tuple(volumes), declared_value=declared
    )
    try:
        options = await conn.provider.quote(conn.token, req)
    except ProviderAuthError:
        await _mark_expired(db, tenant_id)
        raise ShippingError("conta_expirada") from None
    except ProviderRejected:
        raise ShippingError("provedor_recusou") from None
    except ProviderError as e:
        log.warning("%s: cotação falhou (%s)", conn.provider.name, e)
        raise ShippingError("provedor_fora_do_ar") from None
    return QuoteOut(
        provider=conn.provider.name,
        live_mode=conn.provider.live_mode,
        from_zip_code=origin,
        to_zip_code=to_zip,
        options=sort_options(options),
    )


async def quote(
    db: AsyncSession, runtime: ShippingRuntime | None, tenant_id: uuid.UUID, body: QuoteIn
) -> QuoteOut:
    volumes = [Volume(v.weight_grams, v.height_cm, v.width_cm, v.length_cm) for v in body.volumes]
    return await _quote(db, runtime, tenant_id, body.to_zip_code, volumes, body.declared_value)


async def quote_order(
    db: AsyncSession, runtime: ShippingRuntime | None, tenant_id: uuid.UUID, order_id: uuid.UUID
) -> QuoteOut:
    _require(runtime)
    order = await db.scalar(select(Order).where(Order.tenant_id == tenant_id, Order.id == order_id))
    if order is None:
        raise ShippingError("pedido_nao_encontrado")
    if order.delivery_method == "retirada":
        raise ShippingError("pedido_de_retirada")
    if not order.ship_zip_code:
        raise ShippingError("pedido_sem_cep")
    packages = (
        await db.scalars(
            select(FulfillmentPackage)
            .join(FulfillmentTask, FulfillmentTask.id == FulfillmentPackage.task_id)
            .where(
                FulfillmentTask.tenant_id == tenant_id,
                FulfillmentTask.order_id == order.id,
                FulfillmentTask.status != "cancelado",
            )
            .order_by(FulfillmentPackage.number)
        )
    ).all()
    if not packages:
        raise ShippingError("pedido_sem_volumes")
    missing = [
        p.number
        for p in packages
        if None in (p.weight_grams, p.height_cm, p.width_cm, p.length_cm)
        or (p.weight_grams or 0) > 30_000
        or max(p.height_cm or 0, p.width_cm or 0, p.length_cm or 0) > 200
    ]
    if missing:
        raise ShippingError("volumes_sem_medidas", {"volumes": missing})
    volumes = [
        Volume(p.weight_grams or 0, p.height_cm or 0, p.width_cm or 0, p.length_cm or 0)
        for p in packages
    ]
    return await _quote(
        db, runtime, tenant_id, order.ship_zip_code, volumes, order.subtotal or Decimal(0)
    )
