"""Finalização do pedido na loja: entrega, pedido, página do pedido e Pix (WEB-002, ADR-0045).

Tudo roda com a empresa achada pelo `slug` (`service.open_store`). Preço, frete e total são do
servidor; o navegador só escolhe e confere o total que viu.
"""

import hashlib
import secrets
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor
from sysordem_api.catalog.listing import variant_options
from sysordem_api.db import set_rls_context
from sysordem_api.messaging.models import MessagingSettings
from sysordem_api.orders import service as orders
from sysordem_api.orders.models import Order, OrderItem
from sysordem_api.payments import service as payments
from sysordem_api.payments.registry import PaymentsRuntime
from sysordem_api.payments.schemas import PaymentCreate
from sysordem_api.shipping import delivery_service as delivery
from sysordem_api.shipping.delivery_schemas import DeliveryOptionsIn
from sysordem_api.shipping.registry import ShippingRuntime
from sysordem_api.storefront.schemas import (
    CartLineOption,
    CartQuoteIn,
    StoreCheckout,
    StoreDeliveryIn,
    StoreDeliveryOption,
    StoreDeliveryOut,
    StoreOrderAddress,
    StoreOrderCreated,
    StoreOrderCustomer,
    StoreOrderDelivery,
    StoreOrderIn,
    StoreOrderLine,
    StoreOrderOut,
    StorePixOut,
)
from sysordem_api.storefront.service import StoreError, quote_cart
from sysordem_api.tenants.models import Tenant

# Pedido feito pela loja: sem usuário; a trilha de auditoria registra o canal `loja`.
ACTOR = Actor(user_id=None, origin="api")

_PEDIDO_404 = StoreError(404, "pedido_nao_encontrado", "Pedido não encontrado.")
_PIX_OFF = StoreError(409, "pix_indisponivel", "Esta loja não está recebendo Pix online agora.")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> tuple[str, str]:
    """(código para o link, hash para o banco). 32 bytes aleatórios = 43 caracteres."""
    token = secrets.token_urlsafe(32)
    return token, _hash(token)


# ---------- dados da loja ----------


async def checkout_info(
    db: AsyncSession, runtime: PaymentsRuntime | None, tenant: Tenant
) -> tuple[str | None, StoreCheckout]:
    """WhatsApp da loja e se ela recebe Pix online agora."""
    whatsapp = await db.scalar(
        select(MessagingSettings.whatsapp_number).where(MessagingSettings.tenant_id == tenant.id)
    )
    cfg = await payments.checkout_config(db, runtime, tenant.id)
    pix = "pix" in cfg.methods
    return whatsapp, StoreCheckout(pix=pix, sandbox=pix and cfg.live_mode is False)


# ---------- entrega ----------


async def _options(
    db: AsyncSession,
    runtime: ShippingRuntime | None,
    tenant: Tenant,
    zip_code: str | None,
    subtotal: Decimal,
) -> list[StoreDeliveryOption]:
    found = await delivery.options(
        db, runtime, tenant.id, DeliveryOptionsIn(to_zip_code=zip_code, subtotal=subtotal)
    )
    # A transportadora pode desfazer a transação (conta vencida): o contexto da empresa volta.
    await set_rls_context(db, None, tenant.id)
    return [
        StoreDeliveryOption(
            id=o.id,
            kind=o.kind,
            label=o.label,
            company=o.company,
            price=o.price,
            original_price=o.original_price,
            free=o.free,
            days_min=o.days_min,
            days_max=o.days_max,
            instructions=o.instructions,
        )
        for o in found.options
    ]


async def delivery_options(
    db: AsyncSession, runtime: ShippingRuntime | None, tenant: Tenant, body: StoreDeliveryIn
) -> StoreDeliveryOut:
    cart = await quote_cart(db, tenant, CartQuoteIn(items=body.items))
    options = await _options(db, runtime, tenant, body.zip_code, cart.subtotal)
    return StoreDeliveryOut(zip_code=body.zip_code, subtotal=cart.subtotal, options=options)


# ---------- pedido ----------


def request_hash(body: StoreOrderIn) -> str:
    return hashlib.sha256(body.model_dump_json().encode()).hexdigest()


async def _out(
    db: AsyncSession, tenant: Tenant, order: Order, whatsapp: str | None, pix: bool
) -> StoreOrderOut:
    items = list(
        await db.scalars(
            select(OrderItem)
            .where(OrderItem.tenant_id == tenant.id, OrderItem.order_id == order.id)
            .order_by(OrderItem.position)
        )
    )
    opts = await variant_options(db, tenant.id, [i.variant_id for i in items])
    address = None
    if order.delivery_method == "entrega" and order.ship_zip_code is not None:
        address = StoreOrderAddress(
            zip_code=order.ship_zip_code,
            street=order.ship_street or "",
            number=order.ship_number or "",
            complement=order.ship_complement,
            district=order.ship_district or "",
            city=order.ship_city or "",
            state=order.ship_state or "",
        )
    zero = Decimal("0.00")
    return StoreOrderOut(
        number=order.number,
        status=order.status,  # type: ignore[arg-type]
        created_at=order.created_at,
        expires_at=order.expires_at if order.status == "aguardando_pagamento" else None,
        items=[
            StoreOrderLine(
                product_name=i.product_name or "",
                options=[
                    CartLineOption(attribute=o.attribute, value=o.value)
                    for o in opts.get(i.variant_id, [])
                ],
                quantity=int(i.quantity),
                unit_price=i.unit_price or zero,
                total=i.total or zero,
            )
            for i in items
        ],
        subtotal=order.subtotal or zero,
        shipping_amount=order.shipping_amount,
        total=order.total or zero,
        delivery=StoreOrderDelivery(
            method=order.delivery_method,  # type: ignore[arg-type]
            label=order.ship_label,
            address=address,
        ),
        customer=StoreOrderCustomer(
            name=order.customer_name or "",
            whatsapp=order.customer_phone or "",
            email=order.customer_email,
        ),
        notes=order.notes,
        pix_available=pix and order.status == "aguardando_pagamento",
        whatsapp=whatsapp,
    )


def _order_error(e: orders.OrderError) -> StoreError:
    if e.code == "chave_idempotencia_reutilizada":
        return StoreError(409, e.code, "Esta chave já foi usada em outro pedido.")
    # Falta de estoque, item que saiu da loja ou variante inexistente: a mesma resposta.
    return StoreError(
        409, "estoque_insuficiente", "Algum item acabou. Confira a sacola e tente de novo."
    )


async def create_order(
    db: AsyncSession,
    payments_rt: PaymentsRuntime | None,
    shipping_rt: ShippingRuntime | None,
    tenant: Tenant,
    body: StoreOrderIn,
    idempotency_key: str,
) -> tuple[StoreOrderCreated, bool]:
    """Devolve o pedido e se ele foi criado agora (`False` = reenvio da mesma chave)."""
    whatsapp, checkout = await checkout_info(db, payments_rt, tenant)
    body_hash = request_hash(body)
    try:
        existing = await orders.replay(db, tenant.id, idempotency_key, body_hash)
    except orders.OrderError as e:
        raise _order_error(e) from None
    if existing is not None:
        # O código só existe na resposta: no reenvio, um novo substitui o anterior.
        token, digest = new_token()
        existing.public_token_hash = digest
        out = await _out(db, tenant, existing, whatsapp, checkout.pix)
        await db.commit()
        return StoreOrderCreated(**out.model_dump(), token=token), False

    if body.payment == "pix" and not checkout.pix:
        raise _PIX_OFF
    cart = await quote_cart(db, tenant, CartQuoteIn(items=body.items))
    if cart.changed:
        raise StoreError(
            409, "estoque_insuficiente", "Algum item acabou. Confira a sacola e tente de novo."
        )
    address = body.delivery.address
    options = await _options(
        db, shipping_rt, tenant, address.zip_code if address else None, cart.subtotal
    )
    option = next(
        (o for o in options if o.id == body.delivery.option_id), options[0] if options else None
    )  # QUEBRA PROPOSITAL
    if option is None:
        raise StoreError(
            409, "entrega_indisponivel", "Esta forma de entrega não está disponível para o CEP."
        )
    total = cart.subtotal + option.price
    if Decimal(body.expected_total) != total and total < 0:  # QUEBRA PROPOSITAL
        raise StoreError(
            409,
            "total_mudou",
            "O total do pedido mudou. Confira os valores antes de confirmar.",
            {"total": f"{total:.2f}"},
        )

    settings = await orders.get_settings(db, tenant.id)
    minutes = (
        settings.pending_minutes_online
        if body.payment == "pix"
        else settings.pending_minutes_manual
    )
    token, digest = new_token()
    c = body.customer
    try:
        order = await orders.build_store_order(
            db,
            tenant.id,
            ACTOR,
            items=[(i.variant_id, i.quantity) for i in body.items],
            buyer=orders.StoreBuyer(name=c.name, phone=c.whatsapp, email=c.email, cpf=c.cpf),
            delivery_method="retirada" if option.kind == "retirada" else "entrega",
            delivery_label=option.label,
            address=address.model_dump() if address else None,
            shipping_amount=option.price,
            notes=body.notes,
            pending_minutes=minutes,
            idempotency_key=idempotency_key,
            body_hash=body_hash,
            public_token_hash=digest,
        )
        out = await _out(db, tenant, order, whatsapp, checkout.pix)
        await db.commit()
    except orders.OrderError as e:
        await db.rollback()
        raise _order_error(e) from None
    except IntegrityError as e:
        # Mesma chave ao mesmo tempo: o segundo devolve o pedido do primeiro, com código novo.
        await db.rollback()
        if not orders.is_idempotency_race(e):
            raise
        await set_rls_context(db, None, tenant.id)
        return await create_order(db, payments_rt, shipping_rt, tenant, body, idempotency_key)
    return StoreOrderCreated(**out.model_dump(), token=token), True


async def _find(db: AsyncSession, tenant: Tenant, token: str) -> Order:
    order = await db.scalar(
        select(Order).where(
            Order.tenant_id == tenant.id,
            Order.channel == "loja",
            Order.public_token_hash == _hash(token),
        )
    )
    if order is None:
        raise _PEDIDO_404
    return order


async def get_order(
    db: AsyncSession, runtime: PaymentsRuntime | None, tenant: Tenant, token: str
) -> StoreOrderOut:
    order = await _find(db, tenant, token)
    whatsapp, checkout = await checkout_info(db, runtime, tenant)
    return await _out(db, tenant, order, whatsapp, checkout.pix)


_PIX_ERROS: dict[str, tuple[int, str]] = {
    "pedido_nao_aguarda_pagamento": (409, "Este pedido não está aguardando pagamento."),
    "email_pagador_obrigatorio": (422, "O Pix online pede o e-mail de quem paga."),
    "provedor_fora_do_ar": (502, "O Pix não respondeu agora. Tente de novo em instantes."),
}


async def order_pix(
    db: AsyncSession, runtime: PaymentsRuntime | None, tenant: Tenant, token: str
) -> StorePixOut:
    order_id: uuid.UUID = (await _find(db, tenant, token)).id
    try:
        out, _ = await payments.create_charge(
            db, runtime, tenant.id, ACTOR, order_id, PaymentCreate(method="pix")
        )
    except payments.PaymentError as e:
        status, message = _PIX_ERROS.get(e.code, (0, ""))
        if not status:
            raise _PIX_OFF from None  # sem conta, conta vencida, pagamentos desligados
        raise StoreError(status, e.code, message) from None
    if out.pix is None:  # Pix pendente sempre traz o código; outra coisa não é Pix
        raise _PIX_OFF
    return StorePixOut(
        qr_code=out.pix.qr_code,
        qr_code_base64=out.pix.qr_code_base64,
        ticket_url=out.pix.ticket_url,
        amount=Decimal(out.amount),
        expires_at=out.expires_at,
        sandbox=not out.live_mode,
    )
