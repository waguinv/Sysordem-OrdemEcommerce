"""Suporte padrão SysOrdem (SUP-001, ADR-0037).

- A API grava o chamado já como pendente de envio, na mesma transação (a linha é a caixa de saída).
- O worker entrega assinado à SysOrdem Central (`sysordem.support.ticket/v1`) e tenta de novo com
  espera crescente: 1, 2, 4… minutos, no máximo 60, até 12 tentativas.
- A Central devolve situação e resposta (`sysordem.support.event/v1`), assinadas com o mesmo
  segredo; a resposta nova acende o sino de quem abriu.

O chamado leva só: empresa (nome e código público), quem pediu, tela, versão e o relato.
"""

import hashlib
import hmac
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from urllib.parse import quote

import httpx2 as httpx
from pydantic import AwareDatetime, BaseModel, Field, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.catalog.listing import decode_cursor, encode_cursor
from sysordem_api.config import Settings
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.support.models import CentralEventSeen, SupportTicket
from sysordem_api.support.schemas import (
    RATE_LIMIT_PER_HOUR,
    SupportChannelsOut,
    SupportTicketCreate,
    SupportTicketDetail,
    SupportTicketOut,
    SupportTicketPage,
    UnreadCount,
)
from sysordem_api.tenants.models import Tenant

log = logging.getLogger(__name__)

PRODUCT = "sysordem-ecommerce"
TICKET_SCHEMA = "sysordem.support.ticket/v1"
EVENT_SCHEMA = "sysordem.support.event/v1"
MIN_SECRET = 32
REPLAY_WINDOW_S = 300
MAX_ATTEMPTS = 12
MAX_WAIT = timedelta(minutes=60)
BATCH = 20
TIMEOUT_S = 10.0
URGENT_PREFIX = "Urgente: "

_STATUS = {"NEW": "novo", "IN_REVIEW": "em_analise", "RESOLVED": "resolvido"}


class SupportError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Central:
    """Endereço e segredo da SysOrdem Central. Segredo curto conta como desligado."""

    url: str | None
    secret: str | None
    instance: str = "ecommerce-local"

    @property
    def ready(self) -> bool:
        return bool(self.url and self.secret and len(self.secret) >= MIN_SECRET)

    @property
    def tickets_url(self) -> str:
        return f"{(self.url or '').rstrip('/')}/v1/tickets"


def central_from(settings: Settings) -> Central:
    secret = settings.support_central_secret
    return Central(
        settings.support_central_url,
        secret.get_secret_value() if secret else None,
        settings.support_instance_id,
    )


# ---------- funções puras ----------


def wait_after(attempts: int) -> timedelta:
    """Espera antes da próxima tentativa: 1, 2, 4… minutos, no máximo 60."""
    return min(timedelta(minutes=2 ** max(attempts - 1, 0)), MAX_WAIT)


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def verify(
    secret: str | None, timestamp: str | None, signature: str | None, body: bytes, now: datetime
) -> bool:
    """Assinatura da Central, com janela de 300 s. Segredo curto ou ausente: recusa."""
    if not secret or len(secret) < MIN_SECRET or not signature or not timestamp:
        return False
    if not timestamp.isdigit() or len(timestamp) > 12:
        return False
    if abs(now.timestamp() - int(timestamp)) > REPLAY_WINDOW_S:
        return False
    return hmac.compare_digest(sign(secret, timestamp, body), signature)


def protocol(ticket_id: uuid.UUID) -> str:
    return f"ECO-{ticket_id.hex[-6:].upper()}"


def whatsapp_url(number: str | None, tenant: Tenant, user_name: str) -> str | None:
    if not number:
        return None
    msg = (
        f"Olá! Preciso de ajuda com o Ordem+ E-commerce. Empresa: {tenant.name} "
        f"(cód. {tenant.slug}). Usuário: {user_name}."
    )
    return f"https://wa.me/{number}?text={quote(msg)}"


def ticket_payload(t: SupportTicket, central: Central) -> dict[str, Any]:
    """Corpo `sysordem.support.ticket/v1`. Só o que a ADR-0037 permite sair."""
    happened = URGENT_PREFIX + t.happened if t.urgency == "urgente" else t.happened
    label = f"{t.screen_code} · {t.screen_name}" if t.screen_code else t.screen_name
    return {
        "schema": TICKET_SCHEMA,
        "product": PRODUCT,
        "instance": central.instance,
        "ticket_id": str(t.id),
        "protocol": protocol(t.id),
        "created_at": t.created_at.isoformat(),
        "app_version": t.app_version,
        "client_version": t.app_version,
        "tenant": {"id": str(t.tenant_id), "name": t.tenant_label},
        "requester": {
            "id": str(t.requester_id),
            "name": t.requester_name,
            "email": t.requester_email,
            "role": t.requester_role,
        },
        "screen": {
            "code": t.screen_code or "",
            "name": t.screen_name,
            "module": "",
            "path": t.screen_path or "",
            "label": label,
        },
        "error_code": "",
        "report": {"did_what": t.did_what, "expected": t.expected, "happened": happened},
    }


# ---------- API ----------


@dataclass(frozen=True)
class Viewer:
    """Quem consulta: vê todos da empresa com `empresa.editar`, senão só os seus."""

    tenant_id: uuid.UUID
    user_id: uuid.UUID
    sees_all: bool


def _out(t: SupportTicket, viewer: Viewer) -> SupportTicketOut:
    mine = t.requester_id == viewer.user_id
    return SupportTicketOut(
        id=t.id,
        protocol=protocol(t.id),
        central_ref=t.central_ref,
        status=t.status,  # type: ignore[arg-type]
        delivery=t.delivery,  # type: ignore[arg-type]
        urgency=t.urgency,  # type: ignore[arg-type]
        screen_code=t.screen_code,
        screen_name=t.screen_name,
        happened=t.happened,
        reply=t.reply,
        unread=t.unread and mine,
        requester_name=t.requester_name,
        mine=mine,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def _detail(t: SupportTicket, viewer: Viewer) -> SupportTicketDetail:
    return SupportTicketDetail(
        **_out(t, viewer).model_dump(),
        did_what=t.did_what,
        expected=t.expected,
        screen_path=t.screen_path,
        replied_at=t.replied_at,
        resolved_at=t.resolved_at,
    )


def channels(
    central: Central, whatsapp: str | None, tenant: Tenant, user_name: str
) -> SupportChannelsOut:
    return SupportChannelsOut(
        central_ready=central.ready, whatsapp_url=whatsapp_url(whatsapp, tenant, user_name)
    )


async def open_ticket(
    db: AsyncSession,
    *,
    central: Central,
    tenant: Tenant,
    user_id: uuid.UUID,
    user_name: str,
    user_email: str,
    role: str,
    actor: Actor,
    body: SupportTicketCreate,
    now: datetime | None = None,
) -> SupportTicketOut:
    if not central.ready:
        raise SupportError("central_indisponivel")
    now = now or utcnow()
    recent = await db.scalar(
        select(func.count())
        .select_from(SupportTicket)
        .where(
            SupportTicket.tenant_id == tenant.id,
            SupportTicket.requester_id == user_id,
            SupportTicket.created_at > now - timedelta(hours=1),
        )
    )
    if (recent or 0) >= RATE_LIMIT_PER_HOUR:
        raise SupportError("muitos_chamados")
    t = SupportTicket(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        requester_id=user_id,
        requester_name=user_name[:120],
        requester_email=user_email,
        requester_role=role,
        tenant_label=f"{tenant.name} (cód. {tenant.slug})"[:200],
        screen_code=body.screen_code,
        screen_name=body.screen_name or (body.screen_code or "Tela não informada"),
        screen_path=body.screen_path,
        app_version=body.app_version,
        urgency=body.urgency,
        did_what=body.did_what,
        expected=body.expected,
        happened=body.happened,
        status="novo",
        unread=False,
        delivery="enviando",
        attempts=0,
        next_attempt_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(t)
    # Auditoria sem o relato (pode ter texto pessoal): só a tela e a urgência.
    record(
        db,
        tenant_id=tenant.id,
        actor=actor,
        action=AuditAction.SUPORTE_CHAMADO_ABERTO,
        entity_type="support_ticket",
        entity_id=t.id,
        changes={"tela": t.screen_code, "urgencia": t.urgency},
    )
    await db.commit()
    return _out(t, Viewer(tenant.id, user_id, sees_all=False))


def _visible(viewer: Viewer) -> list[Any]:
    conds: list[Any] = [SupportTicket.tenant_id == viewer.tenant_id]
    if not viewer.sees_all:
        conds.append(SupportTicket.requester_id == viewer.user_id)
    return conds


async def list_tickets(
    db: AsyncSession,
    viewer: Viewer,
    *,
    status: str | None,
    mine: bool,
    cursor: str | None,
    limit: int,
) -> SupportTicketPage:
    stmt = select(SupportTicket).where(*_visible(viewer))
    if mine:
        stmt = stmt.where(SupportTicket.requester_id == viewer.user_id)
    if status is not None:
        stmt = stmt.where(SupportTicket.status == status)
    if cursor is not None:
        values = decode_cursor(cursor, 1)
        if values is None or not isinstance(values[0], int):
            raise SupportError("cursor_invalido")
        stmt = stmt.where(SupportTicket.seq < values[0])
    rows = (await db.scalars(stmt.order_by(SupportTicket.seq.desc()).limit(limit + 1))).all()
    page = rows[:limit]
    next_cursor = encode_cursor([page[-1].seq]) if len(rows) > limit else None
    return SupportTicketPage(items=[_out(t, viewer) for t in page], next_cursor=next_cursor)


async def unread_count(db: AsyncSession, viewer: Viewer) -> UnreadCount:
    n = await db.scalar(
        select(func.count())
        .select_from(SupportTicket)
        .where(
            SupportTicket.tenant_id == viewer.tenant_id,
            SupportTicket.requester_id == viewer.user_id,
            SupportTicket.unread.is_(True),
        )
    )
    return UnreadCount(count=n or 0)


async def _get(
    db: AsyncSession, viewer: Viewer, ticket_id: uuid.UUID, lock: bool = False
) -> SupportTicket:
    stmt = select(SupportTicket).where(SupportTicket.id == ticket_id, *_visible(viewer))
    if lock:
        stmt = stmt.with_for_update()
    t = await db.scalar(stmt)
    if t is None:
        raise SupportError("chamado_nao_encontrado")
    return t


async def get_ticket(db: AsyncSession, viewer: Viewer, ticket_id: uuid.UUID) -> SupportTicketDetail:
    return _detail(await _get(db, viewer, ticket_id), viewer)


async def mark_read(db: AsyncSession, viewer: Viewer, ticket_id: uuid.UUID) -> None:
    t = await _get(db, viewer, ticket_id, lock=True)
    if t.requester_id == viewer.user_id and t.unread:
        t.unread = False
        await db.commit()


# ---------- worker: envio à Central ----------


@dataclass
class DeliveryResult:
    sent: int = 0
    retried: int = 0
    failed: int = 0


Outcome = tuple[Literal["ok", "retry", "fail"], str | None]


async def _post(http: httpx.AsyncClient, central: Central, t: SupportTicket) -> Outcome:
    """Devolve ("ok", central_ref), ("retry", erro) ou ("fail", erro). Erro sem dados."""
    body = json.dumps(ticket_payload(t, central), ensure_ascii=False, separators=(",", ":"))
    raw = body.encode()
    ts = str(int(utcnow().timestamp()))
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": str(t.id),
        "X-SysOrdem-Product": PRODUCT,
        "X-SysOrdem-Instance": central.instance,
        "X-SysOrdem-Timestamp": ts,
        "X-SysOrdem-Signature": sign(central.secret or "", ts, raw),
    }
    try:
        r = await http.post(central.tickets_url, content=raw, headers=headers, timeout=TIMEOUT_S)
    except httpx.TimeoutException:
        return "retry", "sem resposta"
    except httpx.HTTPError as err:
        return "retry", f"falha de conexão ({type(err).__name__})"[:60]
    if 200 <= r.status_code < 300 or r.status_code == 409:
        try:
            data = r.json()
        except ValueError:
            data = None
        ref = data.get("central_ref") if isinstance(data, dict) else None
        return "ok", ref if isinstance(ref, str) and len(ref) <= 40 else None
    if r.status_code in (408, 429) or r.status_code >= 500:
        return "retry", f"HTTP {r.status_code}"
    return "fail", f"HTTP {r.status_code}"


async def deliver_due(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    http: httpx.AsyncClient,
    central: Central,
    now: datetime | None = None,
    budget: int = BATCH,
) -> DeliveryResult:
    """Envia os chamados da empresa que já podem ser tentados. Sem commit.

    Com a Central desligada (configuração tirada depois), nada é tentado: o chamado espera."""
    result = DeliveryResult()
    if not central.ready:
        return result
    now = now or utcnow()
    rows = (
        await db.scalars(
            select(SupportTicket)
            .where(
                SupportTicket.tenant_id == tenant_id,
                SupportTicket.delivery == "enviando",
                SupportTicket.next_attempt_at <= now,
            )
            .order_by(SupportTicket.seq)
            .limit(budget)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for t in rows:
        kind, info = await _post(http, central, t)
        t.attempts += 1
        if kind == "ok":
            t.delivery, t.sent_at, t.next_attempt_at, t.last_error = "enviado", now, None, None
            t.central_ref = t.central_ref or info
            result.sent += 1
            continue
        t.last_error = info
        if kind == "fail" or t.attempts >= MAX_ATTEMPTS:
            t.delivery, t.next_attempt_at = "falhou", None
            result.failed += 1
            log.warning("suporte: Central recusou o chamado (%s)", info)
        else:
            t.next_attempt_at = now + wait_after(t.attempts)
            result.retried += 1
    await db.flush()
    return result


# ---------- eventos da Central ----------


class CentralEvent(BaseModel):
    """`sysordem.support.event/v1`."""

    schema_: Literal["sysordem.support.event/v1"] = Field(alias="schema")
    event_id: str = Field(min_length=1, max_length=100)
    type: Literal["status_changed", "replied"]
    ticket_id: str = Field(min_length=4, max_length=100)
    central_ref: str | None = Field(default=None, max_length=40)
    status: Literal["NEW", "IN_REVIEW", "RESOLVED"]
    reply: str | None = Field(default=None, max_length=4000)
    occurred_at: AwareDatetime


async def _tenant_of(db: AsyncSession, ticket_id: uuid.UUID) -> uuid.UUID | None:
    """Empresa do chamado avisado, pela política `consulta_central` (só esta linha)."""
    await db.execute(
        text("SELECT set_config('app.support_ticket', :t, true)"), {"t": str(ticket_id)}
    )
    found = await db.scalar(select(SupportTicket.tenant_id).where(SupportTicket.id == ticket_id))
    await db.commit()  # a configuração some com a transação
    return found


async def handle_event(
    db: AsyncSession,
    central: Central,
    *,
    timestamp: str | None,
    signature: str | None,
    body: bytes,
    request_id: str | None,
    now: datetime | None = None,
) -> int:
    """Devolve o status HTTP: 401 assinatura, 422 fora do contrato, 404 chamado desconhecido,
    senão 200 (aplicado, repetido ou mais antigo que o último)."""
    now = now or utcnow()
    if not central.ready or not verify(central.secret, timestamp, signature, body, now):
        return 401
    try:
        ev = CentralEvent.model_validate_json(body)
    except ValidationError:
        return 422
    try:
        ticket_id = uuid.UUID(ev.ticket_id)
    except ValueError:
        return 404
    tenant_id = await _tenant_of(db, ticket_id)
    if tenant_id is None:
        return 404
    await set_rls_context(db, None, tenant_id)
    seen = await db.get(CentralEventSeen, (tenant_id, ev.event_id))
    if seen is not None:
        return 200
    t = await db.scalar(
        select(SupportTicket)
        .where(SupportTicket.tenant_id == tenant_id, SupportTicket.id == ticket_id)
        .with_for_update()
    )
    if t is None:  # pragma: no cover - a política e o RLS já garantem
        return 404
    applied = _apply(t, ev, now)
    if applied:
        record(
            db,
            tenant_id=tenant_id,
            actor=Actor(user_id=None, origin="webhook", request_id=request_id),
            action=AuditAction.SUPORTE_CHAMADO_ATUALIZADO,
            entity_type="support_ticket",
            entity_id=t.id,
            changes={**applied, "evento": ev.event_id},
        )
    db.add(
        CentralEventSeen(
            tenant_id=tenant_id,
            event_id=ev.event_id,
            ticket_id=ticket_id,
            type=ev.type,
            applied=bool(applied),
            received_at=now,
        )
    )
    try:
        await db.commit()
    except IntegrityError:  # o mesmo evento chegou duas vezes ao mesmo tempo
        await db.rollback()
    return 200


def _apply(t: SupportTicket, ev: CentralEvent, now: datetime) -> dict[str, Any]:
    """Aplica o evento ao chamado. Devolve o que mudou (vazio: nada a fazer).

    Evento mais antigo que o último aplicado é ignorado (entrega fora de ordem é segura). O sino
    usa a hora do recebimento: relógio adiantado na Central não deixa novidade presa."""
    if t.central_event_at is not None and ev.occurred_at <= t.central_event_at:
        return {}
    changed: dict[str, Any] = {}
    t.central_event_at = ev.occurred_at
    if t.central_ref is None and ev.central_ref:
        t.central_ref = ev.central_ref
    status = _STATUS[ev.status]
    if status != t.status:
        changed["situacao"] = {"de": t.status, "para": status}
        t.status = status
        t.resolved_at = now if status == "resolvido" else None
    reply = (ev.reply or "").strip()
    if ev.type == "replied" and reply and reply != t.reply:
        changed["resposta"] = True
        t.reply = reply
        t.replied_at = now
    if changed:
        t.unread = True
        t.updated_at = now
    return changed
