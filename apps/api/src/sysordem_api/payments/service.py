"""Pagamentos: provedor escolhido pela loja, Pix, cartão, devolução e webhook (ADR-0023, 0029).

Ordem de trava: sempre o pedido primeiro (`orders.lock_fresh`), depois as cobranças dele.
O token da loja é lido (e renovado) antes de travar o pedido. Cada cobrança guarda o provedor
e a conta que a criou: só essa conta confere ou devolve aquela cobrança.
"""

import base64
import hashlib
import json
import logging
import math
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.orders import service as orders
from sysordem_api.orders.models import Order
from sysordem_api.payments import ledger
from sysordem_api.payments.crypto import CipherError
from sysordem_api.payments.models import Payment, PaymentAccount, PaymentWebhookEvent
from sysordem_api.payments.provider import (
    CardRequest,
    Charge,
    PaymentProvider,
    PixRequest,
    ProviderAuthError,
    ProviderError,
    Tokens,
)
from sysordem_api.payments.registry import PaymentsRuntime
from sysordem_api.payments.schemas import (
    CardOut,
    CheckoutConfigOut,
    ConnectOut,
    PaymentAccountOut,
    PaymentCreate,
    PaymentOut,
    PixOut,
    ProviderOut,
)
from sysordem_api.tenants import service as tenants
from sysordem_api.tenants.permissions import Permission, permissions_for

log = logging.getLogger(__name__)

STATE_TTL_S = 600
REFRESH_BEFORE = timedelta(days=30)
NO_STOCK_REASON = "Pagamento recebido sem estoque para confirmar"
PAID_AFTER_CANCEL = "Pago depois do cancelamento do pedido"
WRONG_AMOUNT = "Valor pago diferente do cobrado"
ACCOUNT_CHANGED = "Conta de recebimento trocada ou desconectada"
OTHER_METHOD = "Pagamento por outra forma"
ALREADY_PAID = "Pedido já pago por outra cobrança"
MAX_INSTALLMENTS = 12
MAX_CARD_FAILURES = 5
# Id da cobrança com cartão derivado do token (uso único): reenviar o mesmo token devolve a
# mesma cobrança e a mesma chave de idempotência vai ao provedor. O token não é gravado.
_CARD_NS = uuid.UUID("6f1c2a52-6a8e-4f4b-9d0e-2b1a7c9e5d10")


class PaymentError(Exception):
    def __init__(self, code: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


@dataclass(frozen=True)
class Connection:
    """Conta conectada pronta para uso: adaptador, token e quem é a conta no provedor."""

    provider: PaymentProvider
    token: str
    account_ref: str
    live_mode: bool
    public_key: str | None = None

    def owns(self, p: Payment) -> bool:
        return p.provider == self.provider.name and p.account_ref == self.account_ref


def _require(runtime: PaymentsRuntime | None) -> PaymentsRuntime:
    if runtime is None:
        raise PaymentError("pagamentos_indisponiveis")
    return runtime


def _state_key(state: str) -> str:
    return f"pagamentos:oauth:{state}"


# ---------- provedores e conta ----------


def list_providers(runtime: PaymentsRuntime | None) -> list[ProviderOut]:
    if runtime is None:
        return []
    return [
        ProviderOut(
            name=p.name,
            label=p.label,
            methods=list(p.methods),  # type: ignore[arg-type]
            connect_mode=p.connect_mode,
        )
        for p in runtime.providers.values()
    ]


async def _account(db: AsyncSession, tenant_id: uuid.UUID) -> PaymentAccount | None:
    return await db.get(PaymentAccount, tenant_id, populate_existing=True)


async def get_account(
    db: AsyncSession, runtime: PaymentsRuntime | None, tenant_id: uuid.UUID
) -> PaymentAccountOut:
    acc = await _account(db, tenant_id)
    return PaymentAccountOut(
        provider=acc.provider if acc else None,
        status=acc.status if acc else "desconectada",  # type: ignore[arg-type]
        account_label=acc.account_label if acc else None,
        live_mode=acc.live_mode if acc else None,
        connected_at=acc.connected_at if acc else None,
        connected_by=acc.connected_by if acc else None,
        configured=runtime is not None,
    )


async def start_connect(
    runtime: PaymentsRuntime | None,
    redis: Redis,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    provider_name: str,
) -> ConnectOut:
    rt = _require(runtime)
    provider = rt.get(provider_name)
    if provider is None:
        raise PaymentError("provedor_indisponivel")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)  # 86 caracteres (PKCE pede 43 a 128)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    payload = {
        "tenant_id": str(tenant_id),
        "user_id": str(user_id),
        "provider": provider.name,
        "verifier": verifier,
    }
    await redis.set(_state_key(state), json.dumps(payload), ex=STATE_TTL_S)
    return ConnectOut(authorization_url=provider.authorization_url(state, challenge))


def _redirect(rt: PaymentsRuntime | None, ok: bool, reason: str | None = None) -> str:
    base = rt.return_url if rt else "/"
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}mp=conectado" if ok else f"{base}{sep}mp=erro&motivo={reason}"


async def finish_connect(
    db: AsyncSession,
    runtime: PaymentsRuntime | None,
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
        tokens = await provider.exchange_code(code, saved["verifier"])
    except ProviderAuthError:
        return _redirect(runtime, False, "codigo_invalido")
    except ProviderError as e:
        log.warning("%s: conectar falhou (%s)", provider.name, e)
        return _redirect(runtime, False, "provedor_fora_do_ar")
    await set_rls_context(db, user_id, tenant_id)
    actor = Actor(user_id=user_id, origin="api", request_id=request_id)
    previous = await _account(db, tenant_id)
    if previous is not None and (
        previous.provider != provider.name or previous.external_user_id != tokens.external_user_id
    ):
        await _cancel_pending(db, tenant_id, actor)
    await _save_tokens(db, runtime, tenant_id, provider.name, tokens, connected_by=user_id)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.PAGAMENTO_CONTA_CONECTADA,
        entity_type="conta_pagamento",
        entity_id=tenant_id,
        changes={"provedor": provider.name, "teste": not tokens.live_mode},
    )
    await db.commit()
    return _redirect(runtime, True)


async def _save_tokens(
    db: AsyncSession,
    rt: PaymentsRuntime,
    tenant_id: uuid.UUID,
    provider_name: str,
    tokens: Tokens,
    *,
    connected_by: uuid.UUID | None,
) -> PaymentAccount:
    now = utcnow()
    acc = await _account(db, tenant_id)
    if acc is None or connected_by is not None:  # conectar (de novo) troca a conta inteira
        if acc is not None:
            await db.delete(acc)
            await db.flush()
        acc = PaymentAccount(tenant_id=tenant_id, connected_at=now, connected_by=connected_by)
        db.add(acc)
    acc.provider = provider_name
    acc.status = "conectada"
    acc.external_user_id = tokens.external_user_id
    acc.account_label = tokens.account_label or acc.account_label
    acc.public_key = tokens.public_key or acc.public_key
    acc.live_mode = tokens.live_mode
    acc.key_id = rt.cipher.key_id
    acc.access_token_enc = rt.cipher.encrypt(tenant_id, "access", tokens.access_token)
    acc.refresh_token_enc = rt.cipher.encrypt(tenant_id, "refresh", tokens.refresh_token)
    acc.token_expires_at = tokens.expires_at
    acc.updated_at = now
    return acc


async def _cancel_pending(db: AsyncSession, tenant_id: uuid.UUID, actor: Actor) -> int:
    pending = (
        await db.scalars(
            select(Payment).where(Payment.tenant_id == tenant_id, Payment.status == "pendente")
        )
    ).all()
    for p in pending:
        ledger.set_status(db, p, "cancelado", actor, ACCOUNT_CHANGED)
    return len(pending)


async def disconnect(db: AsyncSession, tenant_id: uuid.UUID, actor: Actor) -> None:
    """Apaga os tokens. Pix pendente deixa de valer (sem token não dá para conferir)."""
    acc = await _account(db, tenant_id)
    if acc is None:
        return
    cancelled = await _cancel_pending(db, tenant_id, actor)
    provider_name = acc.provider
    await db.execute(delete(PaymentAccount).where(PaymentAccount.tenant_id == tenant_id))
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.PAGAMENTO_CONTA_DESCONECTADA,
        entity_type="conta_pagamento",
        entity_id=tenant_id,
        changes={"provedor": provider_name, "pix_cancelados": cancelled},
    )
    await db.commit()


async def _mark_expired(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    await db.rollback()
    acc = await _account(db, tenant_id)
    if acc is not None and acc.status != "expirada":
        acc.status = "expirada"
        acc.updated_at = utcnow()
        await db.commit()


async def _connection(db: AsyncSession, rt: PaymentsRuntime, tenant_id: uuid.UUID) -> Connection:
    """Conta pronta para uso; renova o token se vence em menos de 30 dias. Pode fazer commit."""
    acc = await _account(db, tenant_id)
    if acc is None:
        raise PaymentError("conta_nao_conectada")
    provider = rt.get(acc.provider)
    if provider is None:  # a plataforma deixou de oferecer este provedor
        raise PaymentError("pagamentos_indisponiveis")
    if acc.status == "expirada":
        raise PaymentError("conta_expirada")

    def conn(token: str) -> Connection:
        return Connection(provider, token, acc.external_user_id, acc.live_mode, acc.public_key)

    now = utcnow()
    try:
        if acc.token_expires_at - now > REFRESH_BEFORE:
            return conn(rt.cipher.decrypt(tenant_id, "access", acc.access_token_enc))
        refresh = rt.cipher.decrypt(tenant_id, "refresh", acc.refresh_token_enc)
    except CipherError:  # chave trocada sem recifrar: tratar como conta a reconectar
        log.error("pagamentos: token não abre com a chave %s", rt.cipher.key_id)
        await _mark_expired(db, tenant_id)
        raise PaymentError("conta_expirada") from None
    try:
        tokens = await provider.refresh(refresh)
    except ProviderAuthError:
        await _mark_expired(db, tenant_id)
        raise PaymentError("conta_expirada") from None
    except ProviderError:
        if acc.token_expires_at > now:  # ainda vale: renova numa próxima vez
            return conn(rt.cipher.decrypt(tenant_id, "access", acc.access_token_enc))
        raise PaymentError("provedor_fora_do_ar") from None
    await _save_tokens(db, rt, tenant_id, provider.name, tokens, connected_by=None)
    await db.commit()
    return conn(tokens.access_token)


async def checkout_config(
    db: AsyncSession, runtime: PaymentsRuntime | None, tenant_id: uuid.UUID
) -> CheckoutConfigOut:
    """O que a tela precisa para cobrar. Cartão só com chave pública na conta."""
    acc = await _account(db, tenant_id)
    provider = runtime.get(acc.provider) if runtime and acc else None
    methods: list[str] = []
    if acc is not None and provider is not None and acc.status == "conectada":
        methods = [m for m in provider.methods if m != "cartao_credito" or acc.public_key]
    card = "cartao_credito" in methods
    return CheckoutConfigOut(
        provider=acc.provider if acc else None,
        methods=methods,  # type: ignore[arg-type]
        public_key=acc.public_key if acc and card else None,
        max_installments=MAX_INSTALLMENTS,
        live_mode=acc.live_mode if acc else None,
    )


# ---------- cobranças ----------


def _out(p: Payment) -> PaymentOut:
    pix = None
    if p.status == "pendente" and p.qr_code:
        pix = PixOut(qr_code=p.qr_code, qr_code_base64=p.qr_code_base64, ticket_url=p.ticket_url)
    card = None
    if p.method == "cartao_credito" and p.card_brand and p.installments:
        card = CardOut(brand=p.card_brand, installments=p.installments)
    return PaymentOut(
        id=p.id,
        order_id=p.order_id,
        provider=p.provider,
        method=p.method,  # type: ignore[arg-type]
        status=p.status,  # type: ignore[arg-type]
        amount=p.amount,
        pix=pix,
        card=card,
        failure_reason=p.failure_reason,  # type: ignore[arg-type]
        expires_at=p.expires_at,
        paid_at=p.paid_at,
        refunded_at=p.refunded_at,
        live_mode=p.live_mode,
        created_at=p.created_at,
    )


async def _lock_order(db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    try:
        return await orders.lock_fresh(db, tenant_id, order_id)
    except orders.OrderError as e:
        raise PaymentError(e.code, e.details) from None


async def _payments(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, status: str | None = None
) -> list[Payment]:
    q = select(Payment).where(Payment.tenant_id == tenant_id, Payment.order_id == order_id)
    if status:
        q = q.where(Payment.status == status)
    q = q.order_by(Payment.created_at.desc(), Payment.id).execution_options(populate_existing=True)
    return list((await db.scalars(q)).all())


async def create_charge(
    db: AsyncSession,
    runtime: PaymentsRuntime | None,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    body: PaymentCreate,
) -> tuple[PaymentOut, bool]:
    """Devolve (cobrança, criada agora). Um pagamento pendente por pedido."""
    rt = _require(runtime)
    if body.method == "cartao_credito":
        return await _create_card(db, rt, tenant_id, actor, order_id, body)
    conn = await _connection(db, rt, tenant_id)
    order = await _lock_order(db, tenant_id, order_id)
    if order.status != "aguardando_pagamento" or order.total is None or order.expires_at is None:
        raise PaymentError("pedido_nao_aguarda_pagamento", {"status": order.status})
    pending = await _payments(db, tenant_id, order_id, "pendente")
    if pending:
        if pending[0].method != "pix":
            raise PaymentError("pagamento_em_analise")
        return _out(pending[0]), False
    email = body.payer_email or order.customer_email
    if not email:
        raise PaymentError("email_pagador_obrigatorio")
    now = utcnow()
    minutes = max(1, math.ceil((order.expires_at - now).total_seconds() / 60))
    pid = uuid.uuid4()
    req = PixRequest(
        idempotency_key=str(pid),
        external_reference=f"pedido-{order.number}",
        amount=order.total,
        payer_email=email,
        expires_in_minutes=minutes,
    )
    try:
        # Com o pedido travado: dois cliques esperam um pelo outro e recebem o mesmo Pix.
        charge = await conn.provider.create_pix(conn.token, req)
    except ProviderAuthError:
        await _mark_expired(db, tenant_id)
        raise PaymentError("conta_expirada") from None
    except ProviderError as e:
        log.warning("%s: criar Pix falhou (%s)", conn.provider.name, e)
        await db.rollback()
        raise PaymentError("provedor_fora_do_ar") from None
    p = Payment(
        id=pid,
        tenant_id=tenant_id,
        order_id=order_id,
        provider=conn.provider.name,
        account_ref=conn.account_ref,
        method="pix",
        status="pendente",
        amount=order.total,
        provider_ref=charge.ref,
        qr_code=charge.qr_code,
        qr_code_base64=charge.qr_code_base64,
        ticket_url=charge.ticket_url,
        live_mode=conn.live_mode,
        expires_at=order.expires_at,
        created_by=actor.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(p)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.PAGAMENTO_COBRANCA_CRIADA,
        entity_type="pagamento",
        entity_id=pid,
        changes={
            "pedido": str(order_id),
            "numero": order.number,
            "provedor": conn.provider.name,
            "valor": f"{order.total:.2f}",
        },
    )
    await db.commit()
    return _out(p), True


async def _create_card(
    db: AsyncSession,
    rt: PaymentsRuntime,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    body: PaymentCreate,
) -> tuple[PaymentOut, bool]:
    """Cobrança com cartão (ADR-0029). A resposta do provedor vem de uma chamada nossa,
    autenticada: aprovado confirma o pedido na hora; recusado fica `falhou` com o motivo."""
    card = body.card
    if card is None:  # o schema já garante; aqui só para o verificador de tipos
        raise PaymentError("cartao_indisponivel")
    conn = await _connection(db, rt, tenant_id)
    if "cartao_credito" not in conn.provider.methods or not conn.public_key:
        raise PaymentError("cartao_indisponivel")
    pid = uuid.uuid5(_CARD_NS, f"{tenant_id}:{card.token}")
    order = await _lock_order(db, tenant_id, order_id)
    existing = await db.get(Payment, pid, populate_existing=True)
    if existing is not None:  # mesmo token de novo (clique duplo, rede): a mesma cobrança
        if existing.order_id != order_id:
            raise PaymentError("token_ja_usado")
        return _out(existing), False
    if order.status != "aguardando_pagamento" or order.total is None or order.expires_at is None:
        raise PaymentError("pedido_nao_aguarda_pagamento", {"status": order.status})
    payments = await _payments(db, tenant_id, order_id)
    pending = [p for p in payments if p.status == "pendente"]
    if any(p.method == "cartao_credito" for p in pending):
        raise PaymentError("pagamento_em_analise")
    refused = sum(1 for p in payments if p.method == "cartao_credito" and p.status == "falhou")
    if refused >= MAX_CARD_FAILURES:
        raise PaymentError("muitas_tentativas")
    email = body.payer_email or order.customer_email
    if not email:
        raise PaymentError("email_pagador_obrigatorio")
    req = CardRequest(
        idempotency_key=str(pid),
        external_reference=f"pedido-{order.number}",
        amount=order.total,
        payer_email=email,
        payer_cpf=body.payer_cpf,
        token=card.token,
        brand=card.payment_method_id,
        installments=card.installments,
    )
    try:
        charge = await conn.provider.create_card(conn.token, req)
    except ProviderAuthError:
        await _mark_expired(db, tenant_id)
        raise PaymentError("conta_expirada") from None
    except ProviderError as e:
        log.warning("%s: cobrar no cartão falhou (%s)", conn.provider.name, e)
        await db.rollback()
        raise PaymentError("provedor_fora_do_ar") from None
    refused = charge.status == "falhou"
    if not refused:  # o Pix pendente sai antes (um pendente por pedido)
        for old in pending:
            ledger.set_status(db, old, "cancelado", actor, OTHER_METHOD)
        await db.flush()
    now = utcnow()
    p = Payment(
        id=pid,
        tenant_id=tenant_id,
        order_id=order_id,
        provider=conn.provider.name,
        account_ref=conn.account_ref,
        method="cartao_credito",
        # Recusado já nasce `falhou`: não disputa a vaga de pendente com o Pix do pedido.
        status="falhou" if refused else "pendente",
        failure_reason=(charge.failure_reason or "recusado") if refused else None,
        amount=order.total,
        provider_ref=charge.ref,
        installments=card.installments,
        card_brand=card.payment_method_id,
        live_mode=conn.live_mode,
        expires_at=order.expires_at,
        created_by=actor.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(p)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.PAGAMENTO_COBRANCA_CRIADA,
        entity_type="pagamento",
        entity_id=pid,
        changes={
            "pedido": str(order_id),
            "numero": order.number,
            "provedor": conn.provider.name,
            "forma": "cartao_credito",
            "parcelas": card.installments,
            "valor": f"{order.total:.2f}",
            "situacao": p.status,
        },
    )
    await db.flush()
    if not refused:
        await _apply(db, order, p, charge, actor)
    await db.commit()
    await push_refunds(db, rt, tenant_id, order_id, actor)
    return _out(p), True


async def list_charges(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID
) -> list[PaymentOut]:
    await orders.expire_due(db, tenant_id)  # vencido aparece já como expirado
    await db.commit()
    exists = await db.scalar(
        select(Order.id).where(Order.tenant_id == tenant_id, Order.id == order_id)
    )
    if exists is None:
        raise PaymentError("pedido_nao_encontrado")
    return [_out(p) for p in await _payments(db, tenant_id, order_id)]


async def _send_refund(db: AsyncSession, conn: Connection, p: Payment, actor: Actor) -> None:
    """Pede a devolução total ao provedor (depois do commit). Repetir é seguro: mesma chave."""
    charge = await conn.provider.refund(conn.token, p.provider_ref, f"estorno-{p.id}")
    if charge.status == "estornado":
        ledger.set_status(db, p, "estornado", actor)
        await db.commit()


async def refund_charge(
    db: AsyncSession,
    runtime: PaymentsRuntime | None,
    tenant_id: uuid.UUID,
    actor: Actor,
    order_id: uuid.UUID,
    payment_id: uuid.UUID,
    reason: str,
) -> PaymentOut:
    rt = _require(runtime)
    conn = await _connection(db, rt, tenant_id)
    order = await _lock_order(db, tenant_id, order_id)
    p = next((x for x in await _payments(db, tenant_id, order_id) if x.id == payment_id), None)
    if p is None:
        raise PaymentError("pagamento_nao_encontrado")
    if order.status != "cancelado":
        raise PaymentError("pedido_nao_cancelado", {"status": order.status})
    if p.status not in ("aprovado", "estorno_solicitado"):
        raise PaymentError("pagamento_nao_devolvivel", {"status": p.status})
    if not conn.owns(p):
        raise PaymentError("pagamento_de_outra_conta")
    ledger.set_status(db, p, "estorno_solicitado", actor, reason)
    await db.commit()
    try:
        await _send_refund(db, conn, p, actor)
    except ProviderAuthError:
        await _mark_expired(db, tenant_id)
        raise PaymentError("conta_expirada") from None
    except ProviderError as e:
        log.warning("%s: devolução falhou (%s)", conn.provider.name, e)
        raise PaymentError("provedor_fora_do_ar") from None
    return _out(p)


async def push_refunds(
    db: AsyncSession,
    runtime: PaymentsRuntime | None,
    tenant_id: uuid.UUID,
    order_id: uuid.UUID,
    actor: Actor,
) -> None:
    """Depois do commit de um cancelamento: pede as devoluções pendentes. Melhor esforço; o
    que falhar fica `estorno_solicitado` e pode ser repetido pela rota `/refund`."""
    pending = await _payments(db, tenant_id, order_id, "estorno_solicitado")
    if not pending or runtime is None:
        return
    try:
        conn = await _connection(db, runtime, tenant_id)
        for p in pending:
            if conn.owns(p):
                await _send_refund(db, conn, p, actor)
    except (PaymentError, ProviderError) as e:
        log.warning("pagamentos: devolução automática ficou pendente (%s)", e)
        await db.rollback()


# ---------- webhook ----------


async def _tenant_of(
    db: AsyncSession, provider_name: str, ref: str
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Empresa e pedido da cobrança avisada, pela política `consulta_webhook` (só esta linha)."""
    await db.execute(text("SELECT set_config('app.provider_ref', :r, true)"), {"r": ref})
    row = (
        await db.execute(
            select(Payment.tenant_id, Payment.order_id).where(
                Payment.provider == provider_name, Payment.provider_ref == ref
            )
        )
    ).first()
    await db.commit()  # a configuração some com a transação
    return (row[0], row[1]) if row else None


async def _seen(db: AsyncSession, provider_name: str, request_id: str) -> bool:
    found = await db.scalar(
        select(PaymentWebhookEvent.id).where(
            PaymentWebhookEvent.provider == provider_name,
            PaymentWebhookEvent.request_id == request_id,
        )
    )
    return found is not None


def _remember(db: AsyncSession, provider_name: str, request_id: str, data_id: str) -> None:
    db.add(
        PaymentWebhookEvent(
            id=uuid.uuid4(),
            provider=provider_name,
            request_id=request_id,
            data_id=data_id,
            received_at=utcnow(),
        )
    )


async def _apply(db: AsyncSession, order: Order, p: Payment, charge: Charge, actor: Actor) -> None:
    if charge.status == "aprovado":
        if p.status in ("aprovado", "estorno_solicitado", "estornado"):
            return
        if charge.paid_amount is not None and charge.paid_amount != p.amount:
            ledger.set_status(db, p, "falhou", actor, WRONG_AMOUNT)
            return
        ledger.set_status(db, p, "aprovado", actor)
        if order.status == "aguardando_pagamento":
            try:
                await orders.confirm_locked(db, order, actor, p.method, None)
            except orders.OrderError:
                await orders.cancel_unpaid_by_system(db, order, actor, NO_STOCK_REASON)
        elif order.status == "cancelado":
            ledger.set_status(db, p, "estorno_solicitado", actor, PAID_AFTER_CANCEL)
        elif any(
            x.id != p.id and x.status == "aprovado"
            for x in await _payments(db, order.tenant_id, order.id)
        ):  # pago em dobro (Pix que já tinha saído e cartão, por exemplo): devolve este
            ledger.set_status(db, p, "estorno_solicitado", actor, ALREADY_PAID)
        # Já confirmado à mão: fica aprovado para conferência (pode ser o mesmo Pix).
    elif charge.status == "estornado":
        ledger.set_status(db, p, "estornado", actor)
    elif charge.status in ("cancelado", "expirado", "falhou") and p.status == "pendente":
        ledger.set_status(db, p, charge.status, actor)


async def handle_webhook(
    db: AsyncSession,
    runtime: PaymentsRuntime | None,
    provider_name: str,
    *,
    x_signature: str,
    x_request_id: str,
    data_id: str,
    body: bytes,
    request_id: str | None,
) -> int:
    """Devolve o status HTTP: 401 assinatura, 502 provedor fora (ele reenvia), senão 200."""
    provider = runtime.get(provider_name) if runtime else None
    if runtime is None or provider is None:
        return 401
    if not provider.verify_webhook(x_signature, x_request_id, data_id, utcnow()):
        return 401
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        payload = {}
    if not isinstance(payload, dict) or payload.get("type") != "order":
        return 200  # outros tópicos não interessam ao PAY-001
    if await _seen(db, provider.name, x_request_id):
        return 200
    found = await _tenant_of(db, provider.name, data_id)
    if found is None:  # cobrança de fora do sistema
        _remember(db, provider.name, x_request_id, data_id)
        await db.commit()
        return 200
    tenant_id, order_id = found
    await set_rls_context(db, None, tenant_id)
    # Auditoria com o id da requisição da API (como no resto do sistema); o id do aviso do
    # provedor fica em `payment_webhook_events`.
    actor = Actor(user_id=None, origin="webhook", request_id=request_id)
    try:
        conn = await _connection(db, runtime, tenant_id)
    except PaymentError as e:
        if e.code == "provedor_fora_do_ar":
            return 502
        log.warning("pagamentos: aviso sem conta para conferir (%s)", e.code)
        _remember(db, provider.name, x_request_id, data_id)
        await db.commit()
        return 200
    order = await orders.lock_fresh(db, tenant_id, order_id)
    p = next(
        (x for x in await _payments(db, tenant_id, order_id) if x.provider_ref == data_id), None
    )
    if p is None or not conn.owns(p):  # cobrança de uma conta que já não é a da loja
        _remember(db, provider.name, x_request_id, data_id)
        await db.commit()
        return 200
    try:
        charge = await conn.provider.get_charge(conn.token, data_id)
    except ProviderAuthError:
        await _mark_expired(db, tenant_id)
        return 200
    except ProviderError as e:
        log.warning("%s: conferir cobrança falhou (%s)", provider.name, e)
        await db.rollback()
        return 502
    await _apply(db, order, p, charge, actor)
    _remember(db, provider.name, x_request_id, data_id)
    await db.commit()
    await push_refunds(db, runtime, tenant_id, order_id, actor)
    return 200
