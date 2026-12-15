"""Suporte remoto pelo SysOrdem Remote Support (SUP-001 parte B, ADR-0038).

- Só o servidor fala com o painel, assinado como os chamados da Central (HMAC sobre
  "<ts>.<corpo exato>"), com o segredo próprio desta integração.
- O painel cadastra a empresa (pela referência estável), abre o chamado e devolve o link da
  página de suporte. O link leva o acesso depois do `#`: não é guardado nem vai para log.
- Pedir de novo dentro de 8 h aproveita o mesmo chamado e gera outro link (o anterior deixa de
  valer). Chamado encerrado pelo técnico: o pedido daqui fecha e outro é criado.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx2 as httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.config import Settings
from sysordem_api.db import utcnow
from sysordem_api.support.models import RemoteSupportRequest
from sysordem_api.support.schemas import RemoteSupportLink, RemoteSupportStatus
from sysordem_api.support.service import MIN_SECRET, PRODUCT, SupportError, sign
from sysordem_api.tenants.models import Tenant

REQUEST_SCHEMA = "sysordem.remote.support-request/v1"
LINK_PATH = "/api/v1/integracao/produtos/suporte-remoto"
STATUS_PATH = "/api/v1/integracao/produtos/suporte-remoto/situacao"
REUSE = timedelta(hours=8)
CLOSED_TICKET = frozenset({"RESOLVED", "CLOSED"})
TIMEOUT_S = 15.0
NETWORK = 0  # "status" de falha de rede


class PanelError(Exception):
    """Resposta de erro do painel (ou `NETWORK`). Sem detalhes: o painel pode ecoar dados."""

    def __init__(self, status: int) -> None:
        super().__init__(f"painel respondeu {status}")
        self.status = status


@dataclass(frozen=True)
class RemoteSupport:
    """Endereço e segredo do painel. `transport` só nos testes (painel falso)."""

    url: str | None
    secret: str | None
    transport: httpx.AsyncBaseTransport | None = None

    @property
    def ready(self) -> bool:
        return bool(self.url and self.secret and len(self.secret) >= MIN_SECRET)

    async def call(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.ready:
            raise SupportError("remoto_indisponivel")
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        ts = str(int(utcnow().timestamp()))
        headers = {
            "Content-Type": "application/json",
            "X-SysOrdem-Product": PRODUCT,
            "X-SysOrdem-Timestamp": ts,
            "X-SysOrdem-Signature": sign(self.secret or "", ts, raw),
        }
        base = (self.url or "").rstrip("/")
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=TIMEOUT_S) as http:
                r = await http.post(base + path, content=raw, headers=headers)
        except httpx.HTTPError:
            raise PanelError(NETWORK) from None
        if not 200 <= r.status_code < 300:
            raise PanelError(r.status_code)
        try:
            data = r.json()
        except ValueError:
            raise PanelError(502) from None
        if not isinstance(data, dict):
            raise PanelError(502)
        return data


def from_settings(settings: Settings) -> RemoteSupport:
    secret = settings.remote_support_secret
    return RemoteSupport(settings.remote_support_url, secret.get_secret_value() if secret else None)


# ---------- regras puras ----------


def reusable(req: RemoteSupportRequest, now: datetime) -> bool:
    return req.closed_at is None and now - req.created_at < REUSE


def safe_support_url(url: object, base: str) -> str | None:
    """Só a página `/suporte` do próprio painel, com o acesso depois do `#`."""
    if not isinstance(url, str) or len(url) > 2000:
        return None
    u, b = urlsplit(url), urlsplit(base)
    if (u.scheme, u.netloc) != (b.scheme, b.netloc) or u.scheme not in ("https", "http"):
        return None
    if u.path != "/suporte" or u.query or len(u.fragment) < 20:
        return None
    return url


def panel_error_code(status: int) -> str:
    if status == 429:
        return "remoto_muitos_pedidos"
    if status in (NETWORK, 401, 404) or status >= 500:
        return "remoto_fora_do_ar"
    return "remoto_recusado"


def _link(data: dict[str, Any], base: str) -> tuple[str, datetime, int]:
    url = safe_support_url(data.get("support_url"), base)
    number = data.get("ticket_number")
    try:
        expires = datetime.fromisoformat(str(data.get("expires_at")).replace("Z", "+00:00"))
    except ValueError:
        expires = None
    if url is None or expires is None or expires.tzinfo is None:
        raise SupportError("remoto_fora_do_ar")
    if not isinstance(number, int) or isinstance(number, bool) or number < 0:
        raise SupportError("remoto_fora_do_ar")
    return url, expires, number


# ---------- serviço ----------


async def _latest_open(
    db: AsyncSession, tenant_id: uuid.UUID, now: datetime
) -> RemoteSupportRequest | None:
    req = await db.scalar(
        select(RemoteSupportRequest)
        .where(
            RemoteSupportRequest.tenant_id == tenant_id, RemoteSupportRequest.closed_at.is_(None)
        )
        .order_by(RemoteSupportRequest.created_at.desc())
        .limit(1)
    )
    return req if req is not None and reusable(req, now) else None


async def open_remote(
    db: AsyncSession,
    panel: RemoteSupport,
    *,
    tenant: Tenant,
    user_id: uuid.UUID,
    user_name: str,
    user_email: str,
    actor: Actor,
    now: datetime | None = None,
) -> RemoteSupportLink:
    if not panel.ready:
        raise SupportError("remoto_indisponivel")
    now = now or utcnow()

    def body(ref: uuid.UUID) -> dict[str, Any]:
        return {
            "schema": REQUEST_SCHEMA,
            "support_ref": str(ref),
            "company": {"ref": str(tenant.id), "name": tenant.name[:200]},
            "contact": {"name": user_name[:120], "email": user_email},
            "subject": f"Suporte remoto pedido no Ordem+ E-commerce por {user_name}"[:200],
        }

    def new() -> RemoteSupportRequest:
        r = RemoteSupportRequest(
            id=uuid.uuid4(), tenant_id=tenant.id, requester_id=user_id, created_at=now
        )
        db.add(r)
        return r

    req = await _latest_open(db, tenant.id, now)
    reused = req is not None
    if req is None:
        req = new()
    try:
        try:
            data = await panel.call(LINK_PATH, body(req.id))
        except PanelError as e:
            if e.status != 409 or not reused:
                raise
            req.closed_at = now  # o técnico já encerrou aquele chamado: abre outro pedido
            req = new()
            reused = False
            data = await panel.call(LINK_PATH, body(req.id))
        url, expires, number = _link(data, panel.url or "")
    except PanelError as e:
        await db.rollback()
        raise SupportError(panel_error_code(e.status)) from None
    except SupportError:
        await db.rollback()
        raise
    req.ticket_number = number
    req.link_expires_at = expires
    # Sem o link na auditoria: ele leva o acesso.
    record(
        db,
        tenant_id=tenant.id,
        actor=actor,
        action=AuditAction.SUPORTE_REMOTO_PEDIDO,
        entity_type="remote_support_request",
        entity_id=req.id,
        changes={"chamado": number, "novo_chamado": data.get("new_ticket") is True},
    )
    await db.commit()
    return RemoteSupportLink(url=url, expires_at=expires, ticket_number=number)


async def remote_status(
    db: AsyncSession, panel: RemoteSupport, tenant_id: uuid.UUID, now: datetime | None = None
) -> RemoteSupportStatus:
    if not panel.ready:
        raise SupportError("remoto_indisponivel")
    now = now or utcnow()
    req = await _latest_open(db, tenant_id, now)
    if req is None:
        return RemoteSupportStatus(open=False)
    try:
        s = await panel.call(STATUS_PATH, {"support_ref": str(req.id)})
    except PanelError as e:
        if e.status == 404:  # o painel não conhece mais o pedido
            req.closed_at = now
            await db.commit()
            return RemoteSupportStatus(open=False)
        raise SupportError(panel_error_code(e.status)) from None
    if s.get("ticket_status") in CLOSED_TICKET:
        req.closed_at = now
        await db.commit()
        return RemoteSupportStatus(open=False)
    session = s.get("session_status")
    return RemoteSupportStatus(
        open=True,
        ticket_number=req.ticket_number,
        device_registered=s.get("device_registered") is True,
        authorization_pending=s.get("authorization_pending") is True,
        session_status=session[:30] if isinstance(session, str) else None,
    )
