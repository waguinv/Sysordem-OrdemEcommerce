"""Formas de entrega da loja (SHP-002, ADR-0034).

A configuração diz o que a loja oferece; `options` monta, no servidor, o que o cliente pode
escolher para um CEP, com preço, prazo e frete grátis. Problema na transportadora nunca derruba a
retirada nem a entrega própria: só some a parte dela, com o motivo em `carrier_status`.
"""

import logging
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.db import utcnow
from sysordem_api.shipping import service as shipping
from sysordem_api.shipping.delivery_schemas import (
    MAX_ZONES,
    CarrierConfig,
    CarrierServiceOut,
    CarrierServicesOut,
    CarrierStatus,
    DeliveryOptionOut,
    DeliveryOptionsIn,
    DeliveryOptionsOut,
    DeliverySettingsOut,
    DeliverySettingsUpdate,
    DeliveryZoneIn,
    DeliveryZoneOut,
    FreeShippingConfig,
    LocalDeliveryConfig,
    PackageConfig,
    PickupConfig,
)
from sysordem_api.shipping.models import DeliverySettings, DeliveryZone
from sysordem_api.shipping.provider import ProviderAuthError, ProviderError, Volume
from sysordem_api.shipping.registry import ShippingRuntime
from sysordem_api.shipping.service import ShippingError

log = logging.getLogger(__name__)

ZERO = Decimal("0.00")


# ---------- configuração ----------


def _settings_out(row: DeliverySettings | None) -> DeliverySettingsOut:
    if row is None:
        return DeliverySettingsOut(updated_at=None, updated_by=None)
    package = None
    if row.package_weight_grams is not None:
        package = PackageConfig(
            weight_grams=row.package_weight_grams,
            height_cm=row.package_height_cm or 0,
            width_cm=row.package_width_cm or 0,
            length_cm=row.package_length_cm or 0,
        )
    return DeliverySettingsOut(
        pickup=PickupConfig(
            enabled=row.pickup_enabled,
            instructions=row.pickup_instructions,
            ready_in_days=row.pickup_ready_days,
        ),
        local_delivery=LocalDeliveryConfig(enabled=row.local_enabled),
        carrier=CarrierConfig(
            enabled=row.carrier_enabled,
            services=list(row.carrier_services),
            extra_fee=row.carrier_extra_fee,
            extra_days=row.carrier_extra_days,
        ),
        free_shipping=FreeShippingConfig(
            min_amount=row.free_min_amount,
            applies_to=list(row.free_applies_to),  # type: ignore[arg-type]
        ),
        default_package=package,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


async def get_settings(db: AsyncSession, tenant_id: uuid.UUID) -> DeliverySettingsOut:
    row = await db.get(DeliverySettings, tenant_id, populate_existing=True)
    return _settings_out(row)


async def update_settings(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: DeliverySettingsUpdate
) -> DeliverySettingsOut:
    row = await db.get(DeliverySettings, tenant_id, with_for_update=True)
    before = _settings_out(row).model_dump(mode="json", exclude={"updated_at", "updated_by"})
    if row is None:
        row = DeliverySettings(tenant_id=tenant_id)
        db.add(row)
    instructions = (body.pickup.instructions or "").strip() or None
    row.pickup_enabled = body.pickup.enabled
    row.pickup_instructions = instructions
    row.pickup_ready_days = body.pickup.ready_in_days
    row.local_enabled = body.local_delivery.enabled
    row.carrier_enabled = body.carrier.enabled
    row.carrier_services = list(body.carrier.services)
    row.carrier_extra_fee = body.carrier.extra_fee
    row.carrier_extra_days = body.carrier.extra_days
    row.free_min_amount = body.free_shipping.min_amount
    row.free_applies_to = list(body.free_shipping.applies_to)
    pkg = body.default_package
    row.package_weight_grams = pkg.weight_grams if pkg else None
    row.package_height_cm = pkg.height_cm if pkg else None
    row.package_width_cm = pkg.width_cm if pkg else None
    row.package_length_cm = pkg.length_cm if pkg else None
    row.updated_at = utcnow()
    row.updated_by = actor.user_id
    after = _settings_out(row).model_dump(mode="json", exclude={"updated_at", "updated_by"})
    if before != after:
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.ENTREGA_CONFIGURACAO_ALTERADA,
            entity_type="entrega",
            entity_id=tenant_id,
            changes={k: v for k, v in after.items() if before.get(k) != v},
        )
    await db.commit()
    return _settings_out(row)


async def carrier_services(
    db: AsyncSession, runtime: ShippingRuntime | None, tenant_id: uuid.UUID
) -> CarrierServicesOut:
    if runtime is None:
        raise ShippingError("frete_indisponivel")
    conn = await shipping._connection(db, runtime, tenant_id)
    try:
        found = await conn.provider.services(conn.token)
    except ProviderAuthError:
        await shipping._mark_expired(db, tenant_id)
        raise ShippingError("conta_expirada") from None
    except ProviderError as e:
        log.warning("%s: lista de serviços falhou (%s)", conn.provider.name, e)
        raise ShippingError("provedor_fora_do_ar") from None
    found.sort(key=lambda s: ((s.company or "").lower(), s.service.lower()))
    return CarrierServicesOut(
        provider=conn.provider.name,
        live_mode=conn.provider.live_mode,
        services=[
            CarrierServiceOut(service_id=s.service_id, service=s.service, company=s.company)
            for s in found
        ],
    )


# ---------- faixas de CEP ----------


def _zone_out(z: DeliveryZone) -> DeliveryZoneOut:
    return DeliveryZoneOut(
        id=z.id,
        name=z.name,
        zip_start=z.zip_start,
        zip_end=z.zip_end,
        fee=z.fee,
        days_min=z.days_min,
        days_max=z.days_max,
        active=z.active,
        updated_at=z.updated_at,
    )


def _zone_changes(z: DeliveryZone) -> dict[str, Any]:
    return {
        "nome": z.name,
        "cep_inicial": z.zip_start,
        "cep_final": z.zip_end,
        "taxa": str(z.fee),
        "prazo": [z.days_min, z.days_max],
        "ativa": z.active,
    }


async def _lock_zones(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Uma alteração de faixas por vez na empresa: a checagem de sobreposição vale até o commit."""
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"delivery_zones:{tenant_id}"},
    )


async def _check_overlap(
    db: AsyncSession, tenant_id: uuid.UUID, body: DeliveryZoneIn, skip: uuid.UUID | None
) -> None:
    if not body.active:
        return
    q = select(DeliveryZone).where(
        DeliveryZone.tenant_id == tenant_id,
        DeliveryZone.active.is_(True),
        DeliveryZone.zip_start <= body.zip_end,
        DeliveryZone.zip_end >= body.zip_start,
    )
    if skip is not None:
        q = q.where(DeliveryZone.id != skip)
    other = await db.scalar(q.order_by(DeliveryZone.zip_start).limit(1))
    if other is not None:
        raise ShippingError(
            "faixa_sobreposta",
            {
                "id": str(other.id),
                "name": other.name,
                "zip_start": other.zip_start,
                "zip_end": other.zip_end,
            },
        )


async def list_zones(db: AsyncSession, tenant_id: uuid.UUID) -> list[DeliveryZoneOut]:
    rows = await db.scalars(
        select(DeliveryZone)
        .where(DeliveryZone.tenant_id == tenant_id)
        .order_by(DeliveryZone.zip_start, DeliveryZone.zip_end, DeliveryZone.name)
    )
    return [_zone_out(z) for z in rows]


def _apply(z: DeliveryZone, body: DeliveryZoneIn, actor: Actor) -> None:
    z.name = body.name
    z.zip_start = body.zip_start
    z.zip_end = body.zip_end
    z.fee = body.fee
    z.days_min = body.days_min
    z.days_max = body.days_max
    z.active = body.active
    z.updated_at = utcnow()
    z.updated_by = actor.user_id


async def create_zone(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: DeliveryZoneIn
) -> DeliveryZoneOut:
    await _lock_zones(db, tenant_id)
    total = await db.scalar(
        select(func.count()).select_from(DeliveryZone).where(DeliveryZone.tenant_id == tenant_id)
    )
    if (total or 0) >= MAX_ZONES:
        raise ShippingError("limite_de_faixas", {"max": MAX_ZONES})
    await _check_overlap(db, tenant_id, body, None)
    z = DeliveryZone(id=uuid.uuid4(), tenant_id=tenant_id, created_at=utcnow())
    _apply(z, body, actor)
    db.add(z)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.ENTREGA_FAIXA_CRIADA,
        entity_type="faixa_de_entrega",
        entity_id=z.id,
        changes=_zone_changes(z),
    )
    await db.commit()
    return _zone_out(z)


async def _zone(db: AsyncSession, tenant_id: uuid.UUID, zone_id: uuid.UUID) -> DeliveryZone:
    z = await db.scalar(
        select(DeliveryZone)
        .where(DeliveryZone.tenant_id == tenant_id, DeliveryZone.id == zone_id)
        .with_for_update()
    )
    if z is None:
        raise ShippingError("faixa_nao_encontrada")
    return z


async def update_zone(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, zone_id: uuid.UUID, body: DeliveryZoneIn
) -> DeliveryZoneOut:
    await _lock_zones(db, tenant_id)
    z = await _zone(db, tenant_id, zone_id)
    await _check_overlap(db, tenant_id, body, z.id)
    before = _zone_changes(z)
    _apply(z, body, actor)
    after = _zone_changes(z)
    if before != after:
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.ENTREGA_FAIXA_ALTERADA,
            entity_type="faixa_de_entrega",
            entity_id=z.id,
            changes={k: v for k, v in after.items() if before[k] != v},
        )
    await db.commit()
    return _zone_out(z)


async def delete_zone(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, zone_id: uuid.UUID
) -> None:
    await _lock_zones(db, tenant_id)
    z = await _zone(db, tenant_id, zone_id)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.ENTREGA_FAIXA_REMOVIDA,
        entity_type="faixa_de_entrega",
        entity_id=z.id,
        changes=_zone_changes(z),
    )
    await db.delete(z)
    await db.commit()


# ---------- opções ----------


@dataclass(frozen=True)
class Candidate:
    """Opção antes do frete grátis e da ordenação."""

    id: str
    kind: str
    label: str
    company: str | None
    price: Decimal
    days_min: int | None
    days_max: int | None
    instructions: str | None = None


def finish(
    candidates: list[Candidate], free: FreeShippingConfig, subtotal: Decimal
) -> list[DeliveryOptionOut]:
    """Aplica o frete grátis e ordena: retirada primeiro; depois do mais barato e mais rápido.

    Frete grátis: na entrega própria, a taxa vira zero; na transportadora, só a opção mais barata
    (a loja paga a etiqueta). O preço original vai junto para a tela mostrar o desconto.
    """
    qualifies = free.min_amount is not None and subtotal >= free.min_amount
    targets = set(free.applies_to) if qualifies else set()
    cheapest_carrier: str | None = None
    if "transportadora" in targets:
        carriers = [c for c in candidates if c.kind == "transportadora"]
        if carriers:
            best = min(carriers, key=lambda c: (c.price, c.days_max or 0, c.label))
            cheapest_carrier = best.id
    out: list[DeliveryOptionOut] = []
    for c in candidates:
        gratis = c.price > 0 and (
            (c.kind == "entrega_propria" and "entrega_propria" in targets)
            or c.id == cheapest_carrier
        )
        out.append(
            DeliveryOptionOut(
                id=c.id,
                kind=c.kind,  # type: ignore[arg-type]
                label=c.label,
                company=c.company,
                price=ZERO if gratis else c.price,
                original_price=c.price if gratis else None,
                free=gratis or c.price == 0,
                days_min=c.days_min,
                days_max=c.days_max,
                instructions=c.instructions,
            )
        )
    out.sort(key=lambda o: (o.kind != "retirada", o.price, o.days_max or 0, o.label))
    return out


async def _carrier_candidates(
    db: AsyncSession,
    runtime: ShippingRuntime | None,
    tenant_id: uuid.UUID,
    cfg: DeliverySettingsOut,
    body: DeliveryOptionsIn,
) -> tuple[CarrierStatus, list[Candidate], bool | None]:
    if not cfg.carrier.enabled:
        return "desligada", [], None
    if body.to_zip_code is None:
        return "sem_cep", [], None
    if runtime is None:
        return "frete_indisponivel", [], None
    if body.volumes:
        volumes = [
            Volume(v.weight_grams, v.height_cm, v.width_cm, v.length_cm) for v in body.volumes
        ]
    elif cfg.default_package is not None:
        p = cfg.default_package
        volumes = [Volume(p.weight_grams, p.height_cm, p.width_cm, p.length_cm)]
    else:
        return "sem_pacote", [], None
    try:
        quote = await shipping._quote(
            db, runtime, tenant_id, body.to_zip_code, volumes, body.subtotal
        )
    except ShippingError as e:
        status: CarrierStatus = e.code  # type: ignore[assignment]
        return status, [], None
    allowed = set(cfg.carrier.services)
    found = [
        Candidate(
            id=f"{quote.provider}:{o.service_id}",
            kind="transportadora",
            label=o.service,
            company=o.company,
            price=(o.price or ZERO) + cfg.carrier.extra_fee,
            days_min=None
            if o.delivery_days_min is None
            else o.delivery_days_min + cfg.carrier.extra_days,
            days_max=None
            if o.delivery_days_max is None
            else o.delivery_days_max + cfg.carrier.extra_days,
        )
        for o in quote.options
        if o.available and o.price is not None and (not allowed or o.service_id in allowed)
    ]
    return "ok", found, quote.live_mode


async def options(
    db: AsyncSession,
    runtime: ShippingRuntime | None,
    tenant_id: uuid.UUID,
    body: DeliveryOptionsIn,
) -> DeliveryOptionsOut:
    cfg = await get_settings(db, tenant_id)
    candidates: list[Candidate] = []
    if cfg.pickup.enabled:
        candidates.append(
            Candidate(
                id="retirada",
                kind="retirada",
                label="Retirar na loja",
                company=None,
                price=ZERO,
                days_min=cfg.pickup.ready_in_days,
                days_max=cfg.pickup.ready_in_days,
                instructions=cfg.pickup.instructions,
            )
        )
    if cfg.local_delivery.enabled and body.to_zip_code is not None:
        zone = await db.scalar(
            select(DeliveryZone)
            .where(
                DeliveryZone.tenant_id == tenant_id,
                DeliveryZone.active.is_(True),
                DeliveryZone.zip_start <= body.to_zip_code,
                DeliveryZone.zip_end >= body.to_zip_code,
            )
            .order_by(DeliveryZone.zip_start)
            .limit(1)
        )
        if zone is not None:
            candidates.append(
                Candidate(
                    id=f"zona:{zone.id}",
                    kind="entrega_propria",
                    label=zone.name,
                    company=None,
                    price=zone.fee,
                    days_min=zone.days_min,
                    days_max=zone.days_max,
                )
            )
    # Por último: a transportadora pode desfazer a transação (conta vencida), e os dados acima já
    # estão copiados em objetos simples.
    status, found, live_mode = await _carrier_candidates(db, runtime, tenant_id, cfg, body)
    return DeliveryOptionsOut(
        to_zip_code=body.to_zip_code,
        options=finish(candidates + found, cfg.free_shipping, body.subtotal),
        carrier_status=status,
        live_mode=live_mode,
    )
