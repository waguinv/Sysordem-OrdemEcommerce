"""Suporte remoto contra Postgres (SUP-001 parte B, ADR-0038): pedido, reaproveitamento por 8 h,
chamado encerrado, link conferido, aviso de acesso pendente, auditoria e isolamento.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa). O painel é falso (httpx.MockTransport).
"""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.migrate import alembic_config
from sysordem_api.support import remote

pytestmark = pytest.mark.integration

REMOTE = "/api/v1/support/remote"
STATUS = "/api/v1/support/remote/status"
BASE = "https://remoto.teste"
SEGREDO = "r" * 40


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


class PainelFalso:
    """Painel do Remote Support: confere a assinatura e simula chamados por `support_ref`."""

    def __init__(self) -> None:
        self.pedidos: list[dict[str, Any]] = []
        self.chamados: dict[str, int] = {}
        self.encerrados: set[str] = set()
        self.situacao: dict[str, Any] = {
            "ticket_status": "OPEN",
            "link_valid": True,
            "device_registered": True,
            "authorization_pending": True,
            "session_status": "PENDING",
        }
        self.status_forcado: int | None = None
        self.url_devolvida: str | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        corpo = request.content
        ts = request.headers["X-SysOrdem-Timestamp"]
        esperado = hmac.new(SEGREDO.encode(), f"{ts}.".encode() + corpo, hashlib.sha256)
        assert request.headers["X-SysOrdem-Signature"] == "sha256=" + esperado.hexdigest()
        assert request.headers["X-SysOrdem-Product"] == "sysordem-ecommerce"
        if self.status_forcado is not None:
            return httpx.Response(self.status_forcado)
        dados = json.loads(corpo)
        ref = dados["support_ref"]
        if request.url.path == remote.STATUS_PATH:
            if ref not in self.chamados:
                return httpx.Response(404)
            status = "RESOLVED" if ref in self.encerrados else self.situacao["ticket_status"]
            return httpx.Response(200, json=self.situacao | {"ticket_status": status})
        assert request.url.path == remote.LINK_PATH
        if ref in self.encerrados:
            return httpx.Response(409, json={"detail": "pedido encerrado"})
        self.pedidos.append(dados)
        novo = ref not in self.chamados
        self.chamados.setdefault(ref, len(self.chamados) + 1)
        expira = (datetime.now(UTC) + timedelta(hours=8)).isoformat()
        url = self.url_devolvida or f"{BASE}/suporte#{'x' * 30}{len(self.pedidos)}"
        return httpx.Response(
            200,
            json={
                "support_url": url,
                "expires_at": expira,
                "ticket_number": self.chamados[ref],
                "new_ticket": novo,
            },
        )


def _ligar(painel: PainelFalso, *clients: TestClient) -> None:
    for c in clients:
        c.app.state.remote_support = remote.RemoteSupport(  # type: ignore[attr-defined]
            BASE, SEGREDO, httpx.MockTransport(painel.handler)
        )


def test_sem_painel_configurado(cenario: Cenario) -> None:
    assert _ok(cenario.caio.get("/api/v1/support/channels"))["remote_ready"] is False
    _erro(cenario.caio.post(REMOTE), 409, "remoto_indisponivel")
    _erro(cenario.caio.get(STATUS), 409, "remoto_indisponivel")


def test_pedido_reaproveitado_auditado_e_sem_link_guardado(
    cenario: Cenario, sync_engine: Engine
) -> None:
    painel = PainelFalso()
    _ligar(painel, cenario.caio, cenario.bia)
    assert _ok(cenario.caio.get("/api/v1/support/channels"))["remote_ready"] is True
    assert _ok(cenario.caio.get(STATUS)) == {
        "open": False,
        "ticket_number": None,
        "device_registered": False,
        "authorization_pending": False,
        "session_status": None,
    }

    primeiro = _ok(cenario.caio.post(REMOTE))
    assert primeiro["url"].startswith(f"{BASE}/suporte#")
    assert primeiro["ticket_number"] == 1
    [pedido] = painel.pedidos
    assert pedido["schema"] == "sysordem.remote.support-request/v1"
    assert pedido["company"] == {"ref": cenario.a, "name": "Ateliê A"}
    assert pedido["contact"] == {"name": "Caio Equipe", "email": "caio@exemplo.com"}
    assert set(pedido) == {"schema", "support_ref", "company", "contact", "subject"}

    # Outra pessoa da mesma empresa, dentro de 8 h: mesmo chamado, link novo.
    segundo = _ok(cenario.bia.post(REMOTE))
    assert segundo["ticket_number"] == 1 and segundo["url"] != primeiro["url"]
    assert painel.pedidos[1]["support_ref"] == pedido["support_ref"]

    with sync_engine.connect() as conn:
        linhas = conn.execute(text("SELECT * FROM remote_support_requests")).mappings().all()
        auditoria = (
            conn.execute(
                text("SELECT changes FROM audit_log WHERE action = 'suporte.remoto_pedido'")
            )
            .scalars()
            .all()
        )
        tudo = json.dumps([dict(r) for r in linhas], default=str) + json.dumps(auditoria)
    assert len(linhas) == 1 and linhas[0]["ticket_number"] == 1
    assert auditoria == [
        {"chamado": 1, "novo_chamado": True},
        {"chamado": 1, "novo_chamado": False},
    ]
    assert "suporte#" not in tudo  # o link (com o acesso) não fica guardado

    # Aviso de acesso pendente.
    situacao = _ok(cenario.caio.get(STATUS))
    assert (situacao["open"], situacao["authorization_pending"], situacao["ticket_number"]) == (
        True,
        True,
        1,
    )


def test_chamado_encerrado_abre_outro_pedido(cenario: Cenario, sync_engine: Engine) -> None:
    painel = PainelFalso()
    _ligar(painel, cenario.caio)
    _ok(cenario.caio.post(REMOTE))
    ref = painel.pedidos[0]["support_ref"]
    painel.encerrados.add(ref)

    novo = _ok(cenario.caio.post(REMOTE))  # 409 do painel: fecha e pede outro
    assert novo["ticket_number"] == 2
    assert painel.pedidos[-1]["support_ref"] != ref
    with sync_engine.connect() as conn:
        fechados = conn.execute(
            text("SELECT count(*) FROM remote_support_requests WHERE closed_at IS NOT NULL")
        ).scalar_one()
    assert fechados == 1

    # Encerrado pela situação: o cartão some.
    painel.encerrados.add(painel.pedidos[-1]["support_ref"])
    assert _ok(cenario.caio.get(STATUS))["open"] is False


def test_pedido_vencido_abre_outro(cenario: Cenario, sync_engine: Engine) -> None:
    painel = PainelFalso()
    _ligar(painel, cenario.caio)
    _ok(cenario.caio.post(REMOTE))
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE remote_support_requests SET created_at = now() - interval '9 hours'")
        )
    assert _ok(cenario.caio.get(STATUS))["open"] is False
    assert _ok(cenario.caio.post(REMOTE))["ticket_number"] == 2


def test_link_inesperado_e_painel_fora_nao_deixam_pedido(
    cenario: Cenario, sync_engine: Engine
) -> None:
    painel = PainelFalso()
    _ligar(painel, cenario.caio)
    painel.url_devolvida = "https://malicioso.teste/suporte#" + "x" * 30
    _erro(cenario.caio.post(REMOTE), 502, "remoto_fora_do_ar")
    painel.url_devolvida = None
    for status, code, http in (
        (503, "remoto_fora_do_ar", 502),
        (404, "remoto_fora_do_ar", 502),
        (429, "remoto_muitos_pedidos", 429),
        (409, "remoto_recusado", 409),  # empresa inativa no painel
    ):
        painel.status_forcado = status
        _erro(cenario.caio.post(REMOTE), http, code)
    with sync_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM remote_support_requests")) == 0
        assert (
            conn.scalar(
                text("SELECT count(*) FROM audit_log WHERE action = 'suporte.remoto_pedido'")
            )
            == 0
        )


def test_isolamento_entre_empresas(cenario: Cenario) -> None:
    painel = PainelFalso()
    _ligar(painel, cenario.caio, cenario.dani)
    _ok(cenario.caio.post(REMOTE))
    # A outra empresa não vê nem reaproveita o pedido de A.
    assert _ok(cenario.dani.get(STATUS))["open"] is False
    da_b = _ok(cenario.dani.post(REMOTE))
    assert da_b["ticket_number"] == 2
    assert painel.pedidos[1]["company"]["ref"] == cenario.b
    assert painel.pedidos[1]["support_ref"] != painel.pedidos[0]["support_ref"]


def test_migracao_0023_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    painel = PainelFalso()
    _ligar(painel, cenario.caio)
    _ok(cenario.caio.post(REMOTE))
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0022")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('remote_support_requests')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.caio.get(STATUS))["open"] is False
