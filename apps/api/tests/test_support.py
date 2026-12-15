"""Suporte padrão SysOrdem contra Postgres (SUP-001, ADR-0037): abrir chamado, quem vê o quê,
envio assinado à Central pelo worker, novas tentativas e eventos de volta (sino).

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import asyncio
import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text

from sysordem_api import jobs
from sysordem_api.config import Settings
from sysordem_api.db import make_engine, make_sessionmaker
from sysordem_api.migrate import alembic_config
from sysordem_api.support import service as support
from sysordem_api.support.schemas import RATE_LIMIT_PER_HOUR

pytestmark = pytest.mark.integration

TICKETS = "/api/v1/support/tickets"
EVENTS = "/api/v1/support/central/events"
URL = "http://central.teste/api"
SEGREDO = "s" * 40
WHATS = "5511999990000"
RELATO = {"happened": "O pedido não salva", "screen_code": "ECO-PED-01", "screen_name": "Pedidos"}


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


def _ligar(*clients: TestClient, **extra: Any) -> None:
    """Liga a Central (e o WhatsApp) na API desses clientes, como no servidor."""
    for c in clients:
        atual: Settings = c.app.state.settings  # type: ignore[attr-defined]
        c.app.state.settings = atual.model_copy(  # type: ignore[attr-defined]
            update={
                "support_central_url": URL,
                "support_central_secret": SecretStr(SEGREDO),
                "support_instance_id": "ecommerce-teste",
                "support_whatsapp": WHATS,
            }
            | extra
        )


def _linha(engine: Engine, ticket: str) -> dict[str, Any]:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM support_tickets WHERE id = :t"), {"t": ticket}
        ).mappings()
        return dict(row.one())


class CentralFalsa:
    """Recebe os chamados, confere a assinatura e responde com `status` (e `central_ref`)."""

    def __init__(self, status: int = 201, erro_de_rede: bool = False) -> None:
        self.status = status
        self.erro_de_rede = erro_de_rede
        self.recebidos: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.erro_de_rede:
            raise httpx.ConnectError("fora do ar")
        assert str(request.url) == URL + "/v1/tickets"
        corpo = request.content
        ts = request.headers["X-SysOrdem-Timestamp"]
        esperado = hmac.new(SEGREDO.encode(), f"{ts}.".encode() + corpo, hashlib.sha256)
        assert request.headers["X-SysOrdem-Signature"] == "sha256=" + esperado.hexdigest()
        assert request.headers["X-SysOrdem-Product"] == "sysordem-ecommerce"
        assert request.headers["X-SysOrdem-Instance"] == "ecommerce-teste"
        dados = json.loads(corpo)
        assert request.headers["Idempotency-Key"] == dados["ticket_id"]
        self.recebidos.append(dados)
        return httpx.Response(self.status, json={"central_ref": "CTR-00042"})


def _worker(
    settings: Settings, central: CentralFalsa, now: datetime | None = None
) -> jobs.SupportRunResult:
    async def go() -> jobs.SupportRunResult:
        engine = make_engine(settings.database_url.get_secret_value())
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(central.handler)) as http:
                return await jobs.run_support(
                    make_sessionmaker(engine),
                    http,
                    support.Central(URL, SEGREDO, "ecommerce-teste"),
                    now,
                )
        finally:
            await engine.dispose()

    return asyncio.run(go())


def _evento(
    c: TestClient,
    ticket: str,
    *,
    tipo: str = "status_changed",
    status: str = "IN_REVIEW",
    reply: str | None = None,
    event_id: str | None = None,
    quando: datetime | None = None,
    segredo: str = SEGREDO,
    ts: int | None = None,
    extra: dict[str, Any] | None = None,
) -> httpx.Response:
    body: dict[str, Any] = {
        "schema": "sysordem.support.event/v1",
        "event_id": event_id or str(uuid.uuid4()),
        "type": tipo,
        "ticket_id": ticket,
        "central_ref": "CTR-00042",
        "status": status,
        "occurred_at": (quando or datetime.now(UTC)).isoformat(),
    }
    if reply is not None:
        body["reply"] = reply
    body |= extra or {}
    raw = json.dumps(body).encode()
    stamp = str(ts if ts is not None else int(time.time()))
    sig = hmac.new(segredo.encode(), f"{stamp}.".encode() + raw, hashlib.sha256).hexdigest()
    return c.post(
        EVENTS,
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-SysOrdem-Timestamp": stamp,
            "X-SysOrdem-Signature": "sha256=" + sig,
        },
    )


def test_sem_central_so_whatsapp_e_nada_entra(cenario: Cenario, sync_engine: Engine) -> None:
    canais = _ok(cenario.caio.get("/api/v1/support/channels"))
    assert canais == {"central_ready": False, "whatsapp_url": None, "remote_ready": False}
    _erro(cenario.caio.post(TICKETS, json=RELATO), 409, "central_indisponivel")
    # Segredo curto conta como desligado.
    _ligar(cenario.caio, support_central_secret=SecretStr("curto"))
    _erro(cenario.caio.post(TICKETS, json=RELATO), 409, "central_indisponivel")
    with sync_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM support_tickets")) == 0


def test_abrir_chamado_canais_auditoria_e_limite(cenario: Cenario, sync_engine: Engine) -> None:
    _ligar(cenario.caio)
    canais = _ok(cenario.caio.get("/api/v1/support/channels"))
    assert canais["central_ready"] is True
    assert canais["whatsapp_url"].startswith(f"https://wa.me/{WHATS}?text=")
    assert "Caio%20Equipe" in canais["whatsapp_url"]
    assert "atelie-a" in canais["whatsapp_url"]

    _erro(cenario.caio.post(TICKETS, json={"happened": "x"}), 422, "dados_invalidos")
    t = _ok(cenario.caio.post(TICKETS, json=RELATO | {"urgency": "urgente"}), 201)
    assert t["protocol"].startswith("ECO-") and len(t["protocol"]) == 10
    assert (t["status"], t["delivery"], t["mine"], t["unread"]) == (
        "novo",
        "enviando",
        True,
        False,
    )
    linha = _linha(sync_engine, t["id"])
    assert linha["tenant_id"] == uuid.UUID(cenario.a)  # empresa da sessão, nunca do corpo
    assert linha["requester_email"] == "caio@exemplo.com"
    assert linha["tenant_label"] == "Ateliê A (cód. atelie-a)"
    with sync_engine.connect() as conn:
        audit = conn.execute(
            text("SELECT changes FROM audit_log WHERE action = 'suporte.chamado_aberto'")
        ).scalar_one()
    assert audit == {"tela": "ECO-PED-01", "urgencia": "urgente"}  # sem o relato

    for _ in range(RATE_LIMIT_PER_HOUR - 1):
        _ok(cenario.caio.post(TICKETS, json=RELATO), 201)
    _erro(cenario.caio.post(TICKETS, json=RELATO), 429, "muitos_chamados")


def test_quem_ve_o_que_e_isolamento(cenario: Cenario) -> None:
    _ligar(cenario.caio, cenario.bia, cenario.dani)
    do_caio = _ok(cenario.caio.post(TICKETS, json=RELATO), 201)["id"]
    da_bia = _ok(cenario.bia.post(TICKETS, json=RELATO), 201)["id"]
    _ok(cenario.dani.post(TICKETS, json=RELATO), 201)

    # Equipe vê só os seus; administradora e dona veem os da empresa.
    assert [t["id"] for t in _ok(cenario.caio.get(TICKETS))["items"]] == [do_caio]
    _erro(cenario.caio.get(f"{TICKETS}/{da_bia}"), 404, "chamado_nao_encontrado")
    todos = _ok(cenario.bia.get(TICKETS))["items"]
    assert [t["id"] for t in todos] == [da_bia, do_caio]
    assert [t["mine"] for t in todos] == [True, False]
    assert [t["id"] for t in _ok(cenario.bia.get(TICKETS, params={"mine": True}))["items"]] == [
        da_bia
    ]
    assert len(_ok(cenario.ana.get(TICKETS))["items"]) == 2
    det = _ok(cenario.ana.get(f"{TICKETS}/{do_caio}"))
    assert (det["requester_name"], det["mine"]) == ("Caio Equipe", False)

    # Outra empresa não vê nem marca.
    assert [t["requester_name"] for t in _ok(cenario.dani.get(TICKETS))["items"]] == ["Dani Outra"]
    _erro(cenario.dani.get(f"{TICKETS}/{do_caio}"), 404, "chamado_nao_encontrado")
    _erro(cenario.dani.post(f"{TICKETS}/{do_caio}/read"), 404, "chamado_nao_encontrado")

    # Paginação.
    pag = _ok(cenario.bia.get(TICKETS, params={"limit": 1}))
    seg = _ok(cenario.bia.get(TICKETS, params={"limit": 1, "cursor": pag["next_cursor"]}))
    assert [t["id"] for t in seg["items"]] == [do_caio]
    _erro(cenario.bia.get(TICKETS, params={"cursor": "lixo"}), 422, "cursor_invalido")


def test_worker_envia_assinado_e_sem_dados_de_clientes(
    cenario: Cenario, settings: Settings, sync_engine: Engine
) -> None:
    _ligar(cenario.caio)
    t = _ok(cenario.caio.post(TICKETS, json=RELATO | {"urgency": "urgente"}), 201)
    central = CentralFalsa()
    r = _worker(settings, central)
    assert (r.sent, r.retried, r.failed, r.errors) == (1, 0, 0, 0)
    [corpo] = central.recebidos
    assert corpo["schema"] == "sysordem.support.ticket/v1"
    assert corpo["ticket_id"] == t["id"]
    assert corpo["report"]["happened"] == "Urgente: O pedido não salva"
    assert corpo["tenant"] == {"id": cenario.a, "name": "Ateliê A (cód. atelie-a)"}
    assert set(corpo) == {
        "schema",
        "product",
        "instance",
        "ticket_id",
        "protocol",
        "created_at",
        "app_version",
        "client_version",
        "tenant",
        "requester",
        "screen",
        "error_code",
        "report",
    }
    assert set(corpo["requester"]) == {"id", "name", "email", "role"}
    det = _ok(cenario.caio.get(f"{TICKETS}/{t['id']}"))
    assert (det["delivery"], det["central_ref"]) == ("enviado", "CTR-00042")
    assert _worker(settings, central).sent == 0  # nada mais a enviar


def test_worker_tenta_de_novo_e_desiste(
    cenario: Cenario, settings: Settings, sync_engine: Engine
) -> None:
    _ligar(cenario.caio)
    t = _ok(cenario.caio.post(TICKETS, json=RELATO), 201)["id"]

    r = _worker(settings, CentralFalsa(status=503))
    assert (r.sent, r.retried) == (0, 1)
    linha = _linha(sync_engine, t)
    assert (linha["delivery"], linha["attempts"], linha["last_error"]) == (
        "enviando",
        1,
        "HTTP 503",
    )
    assert _worker(settings, CentralFalsa()).sent == 0  # ainda esperando a vez

    depois = datetime.now(UTC) + timedelta(minutes=2)
    r = _worker(settings, CentralFalsa(erro_de_rede=True), depois)
    assert r.retried == 1
    assert _linha(sync_engine, t)["last_error"] == "falha de conexão (ConnectError)"

    depois += timedelta(minutes=5)
    r = _worker(settings, CentralFalsa(status=400), depois)  # segredo ou corpo errado
    assert r.failed == 1
    linha = _linha(sync_engine, t)
    assert (linha["delivery"], linha["attempts"], linha["next_attempt_at"]) == (
        "falhou",
        3,
        None,
    )

    # 409: a Central já tinha recebido; conta como enviado.
    t2 = _ok(cenario.caio.post(TICKETS, json=RELATO), 201)["id"]
    assert _worker(settings, CentralFalsa(status=409)).sent == 1
    assert _linha(sync_engine, t2)["delivery"] == "enviado"


def test_eventos_da_central_e_sino(
    cenario: Cenario, client: TestClient, sync_engine: Engine
) -> None:
    _ligar(cenario.caio, cenario.bia, client)
    t = _ok(cenario.caio.post(TICKETS, json=RELATO), 201)["id"]
    base = datetime.now(UTC)

    # Assinatura errada, velha, corpo fora do contrato, chamado desconhecido.
    assert _evento(client, t, segredo="x" * 40).status_code == 401
    assert _evento(client, t, ts=int(time.time()) - 400).status_code == 401
    assert _evento(client, t, extra={"status": "PERDIDO"}).status_code == 422
    assert _evento(client, str(uuid.uuid4())).status_code == 404
    assert _evento(client, "nao-e-uuid").status_code == 404

    ev = str(uuid.uuid4())
    assert _evento(client, t, event_id=ev, quando=base).status_code == 200
    det = _ok(cenario.caio.get(f"{TICKETS}/{t}"))
    assert (det["status"], det["unread"], det["central_ref"]) == (
        "em_analise",
        True,
        "CTR-00042",
    )
    assert _ok(cenario.caio.get(f"{TICKETS}/unread")) == {"count": 1}
    assert _ok(cenario.bia.get(f"{TICKETS}/{t}"))["unread"] is False  # o sino é de quem abriu

    # Resposta, repetição e evento antigo.
    r = _evento(
        client,
        t,
        tipo="replied",
        status="RESOLVED",
        reply=" Corrigido! ",
        quando=base + timedelta(minutes=1),
    )
    assert r.status_code == 200
    assert _evento(client, t, event_id=ev, quando=base).status_code == 200  # repetido
    antigo = _evento(client, t, status="NEW", quando=base - timedelta(minutes=5))
    assert antigo.status_code == 200
    det = _ok(cenario.caio.get(f"{TICKETS}/{t}"))
    assert (det["status"], det["reply"]) == ("resolvido", "Corrigido!")
    assert det["resolved_at"] is not None and det["replied_at"] is not None
    with sync_engine.connect() as conn:
        vistos = conn.execute(
            text("SELECT applied FROM support_central_events ORDER BY received_at")
        ).scalars()
        assert list(vistos) == [True, True, False]
        acoes = conn.execute(
            text(
                "SELECT origin, actor_user_id FROM audit_log"
                " WHERE action = 'suporte.chamado_atualizado'"
            )
        ).all()
    assert [tuple(a) for a in acoes] == [("webhook", None), ("webhook", None)]

    # Marcar como visto: só quem abriu apaga o sino.
    assert cenario.bia.post(f"{TICKETS}/{t}/read").status_code == 204
    assert _ok(cenario.caio.get(f"{TICKETS}/unread")) == {"count": 1}
    assert cenario.caio.post(f"{TICKETS}/{t}/read").status_code == 204
    assert _ok(cenario.caio.get(f"{TICKETS}/unread")) == {"count": 0}


def test_eventos_sem_central_configurada_recusam(cenario: Cenario, client: TestClient) -> None:
    _ligar(cenario.caio)
    t = _ok(cenario.caio.post(TICKETS, json=RELATO), 201)["id"]
    assert _evento(client, t).status_code == 401  # este servidor não tem o segredo


def test_migracao_0022_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _ligar(cenario.caio)
    _ok(cenario.caio.post(TICKETS, json=RELATO), 201)
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0021")
    try:
        with sync_engine.connect() as conn:
            for tabela in ("support_tickets", "support_central_events"):
                assert conn.scalar(text(f"SELECT to_regclass('{tabela}')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.caio.get(TICKETS))["items"] == []
