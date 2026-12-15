"""Suporte remoto (SUP-001 parte B, ADR-0038): regras puras e cliente assinado, sem banco."""

import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx2 as httpx
import pytest

from sysordem_api.support import remote
from sysordem_api.support.service import SupportError

BASE = "https://remoto.teste"
SEGREDO = "r" * 32
AGORA = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
TOKEN = "#" + "t" * 40


def test_painel_so_fica_pronto_com_segredo_forte() -> None:
    assert remote.RemoteSupport(BASE, SEGREDO).ready
    assert not remote.RemoteSupport(BASE, "curto").ready
    assert not remote.RemoteSupport(None, SEGREDO).ready


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        (f"{BASE}/suporte{TOKEN}", True),
        (f"{BASE}/suporte#curto", False),
        (f"{BASE}/suporte", False),
        (f"{BASE}/outra{TOKEN}", False),
        (f"{BASE}/suporte?x=1{TOKEN}", False),
        (f"https://malicioso.teste/suporte{TOKEN}", False),
        (f"http://remoto.teste/suporte{TOKEN}", False),
        (f"https://remoto.teste.malicioso.com/suporte{TOKEN}", False),
        (12, False),
        (None, False),
    ],
)
def test_link_so_da_pagina_de_suporte_do_proprio_painel(url: object, ok: bool) -> None:
    assert (remote.safe_support_url(url, BASE) is not None) is ok


def test_erros_do_painel_viram_mensagens_simples() -> None:
    assert remote.panel_error_code(429) == "remoto_muitos_pedidos"
    for s in (remote.NETWORK, 401, 404, 500, 503):
        assert remote.panel_error_code(s) == "remoto_fora_do_ar"
    for s in (400, 409, 422):
        assert remote.panel_error_code(s) == "remoto_recusado"


def test_pedido_vale_por_8_horas_enquanto_aberto() -> None:
    req = SimpleNamespace(closed_at=None, created_at=AGORA - timedelta(hours=7, minutes=59))
    assert remote.reusable(req, AGORA)  # type: ignore[arg-type]
    req.created_at = AGORA - timedelta(hours=8)
    assert not remote.reusable(req, AGORA)  # type: ignore[arg-type]
    req.created_at, req.closed_at = AGORA, AGORA
    assert not remote.reusable(req, AGORA)  # type: ignore[arg-type]


def test_resposta_do_link_conferida() -> None:
    ok = {"support_url": f"{BASE}/suporte{TOKEN}", "expires_at": "2026-12-15T20:00:00Z"}
    url, expires, n = remote._link(ok | {"ticket_number": 7}, BASE)
    assert (url, expires.hour, n) == (ok["support_url"], 20, 7)
    for ruim in (
        ok | {"ticket_number": "7"},
        ok | {"ticket_number": True},
        ok | {"ticket_number": 7, "expires_at": "amanhã"},
        ok | {"ticket_number": 7, "expires_at": "2026-12-15T20:00:00"},  # sem fuso
        ok | {"ticket_number": 7, "support_url": "https://x.teste/suporte" + TOKEN},
    ):
        with pytest.raises(SupportError) as e:
            remote._link(ruim, BASE)
        assert e.value.code == "remoto_fora_do_ar"


def _chamar(resposta: httpx.Response | None) -> tuple[dict[str, Any], dict[str, Any]]:
    visto: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if resposta is None:
            raise httpx.ConnectError("fora")
        visto["url"] = str(request.url)
        visto["headers"] = dict(request.headers)
        visto["body"] = request.content
        return resposta

    painel = remote.RemoteSupport(BASE + "/", SEGREDO, httpx.MockTransport(handler))
    dados = asyncio.run(painel.call(remote.LINK_PATH, {"a": "é"}))
    return dados, visto


def test_chamada_assinada_com_o_corpo_exato() -> None:
    dados, visto = _chamar(httpx.Response(200, json={"ok": True}))
    assert dados == {"ok": True}
    assert visto["url"] == BASE + remote.LINK_PATH
    h = visto["headers"]
    assert h["x-sysordem-product"] == "sysordem-ecommerce"
    esperado = hmac.new(
        SEGREDO.encode(), f"{h['x-sysordem-timestamp']}.".encode() + visto["body"], hashlib.sha256
    )
    assert h["x-sysordem-signature"] == "sha256=" + esperado.hexdigest()
    assert json.loads(visto["body"]) == {"a": "é"}


@pytest.mark.parametrize(
    ("resposta", "status"),
    [
        (None, remote.NETWORK),
        (httpx.Response(409), 409),
        (httpx.Response(503), 503),
        (httpx.Response(200, content=b"nao e json"), 502),
        (httpx.Response(200, json=[1, 2]), 502),
    ],
)
def test_falhas_do_painel(resposta: httpx.Response | None, status: int) -> None:
    with pytest.raises(remote.PanelError) as e:
        _chamar(resposta)
    assert e.value.status == status


def test_sem_configuracao_nao_chama() -> None:
    with pytest.raises(SupportError) as e:
        asyncio.run(remote.RemoteSupport(None, None).call(remote.LINK_PATH, {}))
    assert e.value.code == "remoto_indisponivel"
