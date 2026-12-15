"""Automações: validações da configuração (AUT-001, ADR-0036), sem banco."""

from typing import Any

import pytest
from pydantic import ValidationError

from sysordem_api.automations.schemas import ALL_EVENTS, AutomationSettingsUpdate


def _cfg(**kw: Any) -> AutomationSettingsUpdate:
    return AutomationSettingsUpdate.model_validate(kw)


def test_padroes_desligado_com_todos_os_eventos() -> None:
    cfg = _cfg()
    assert (cfg.enabled, cfg.notify_email) == (False, None)
    assert tuple(cfg.events) == ALL_EVENTS
    assert (cfg.low_stock_threshold, cfg.daily_summary_hour) == (2, 20)


def test_ligar_exige_email_e_evento() -> None:
    _cfg(enabled=True, notify_email="loja@exemplo.com")
    with pytest.raises(ValidationError, match="e-mail"):
        _cfg(enabled=True)
    with pytest.raises(ValidationError, match="ao menos um evento"):
        _cfg(enabled=True, notify_email="loja@exemplo.com", events=[])
    # Desligado pode ficar sem e-mail e sem eventos.
    _cfg(enabled=False, events=[])


@pytest.mark.parametrize(
    "ruim",
    [
        {"events": ["pedido.novo", "pedido.novo"]},
        {"events": ["teste"]},  # teste só pelo botão, não é assinável
        {"events": ["pedido.cancelado"]},
        {"notify_email": "nao-e-email"},
        {"low_stock_threshold": -1},
        {"low_stock_threshold": 1000},
        {"daily_summary_hour": 24},
    ],
)
def test_configuracao_invalida(ruim: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _cfg(**ruim)


# ---------- serviço: funções puras e a entrega (sem banco) ----------

import asyncio  # noqa: E402
import hashlib  # noqa: E402
import hmac  # noqa: E402
import json  # noqa: E402
import uuid  # noqa: E402
from datetime import UTC, date, datetime, timedelta  # noqa: E402
from decimal import Decimal  # noqa: E402

import httpx2 as httpx  # noqa: E402

from sysordem_api.automations import service  # noqa: E402
from sysordem_api.automations.models import AutomationEvent, AutomationSettings  # noqa: E402


def test_espera_cresce_ate_uma_hora() -> None:
    minutos = [service.wait_after(n).total_seconds() / 60 for n in range(1, 9)]
    assert minutos == [1, 2, 4, 8, 16, 32, 60, 60]


def test_assinatura_hmac_sobre_timestamp_e_corpo() -> None:
    corpo = service.body_bytes({"b": 1, "a": "ç"})
    assert corpo == '{"a":"ç","b":1}'.encode()  # ordem fixa: a mesma assinatura sempre
    esperado = hmac.new(b"s", b"1700000000." + corpo, hashlib.sha256).hexdigest()
    assert service.sign("s", 1700000000, corpo) == "sha256=" + esperado
    assert service.sign("outro", 1700000000, corpo) != service.sign("s", 1700000000, corpo)


def test_dia_de_brasilia() -> None:
    # 01:30 UTC do dia 15 ainda é dia 14 em Brasília (22:30).
    hoje, inicio, _ = service.local_day(datetime(2026, 12, 15, 1, 30, tzinfo=UTC))
    assert hoje == date(2026, 12, 14)
    assert inicio == datetime(2026, 12, 14, 3, 0, tzinfo=UTC)


def _conf(**kw: object) -> AutomationSettings:
    base: dict[str, object] = {
        "enabled": True,
        "events": ["resumo.diario"],
        "daily_summary_hour": 20,
        "last_summary_on": None,
    }
    return AutomationSettings(**(base | kw))


def test_hora_do_resumo() -> None:
    antes = datetime(2026, 12, 14, 22, 59, tzinfo=UTC)  # 19:59 em Brasília
    depois = datetime(2026, 12, 14, 23, 0, tzinfo=UTC)  # 20:00 em Brasília
    assert not service.summary_due(_conf(), antes)
    assert service.summary_due(_conf(), depois)
    assert not service.summary_due(_conf(last_summary_on=date(2026, 12, 14)), depois)
    assert service.summary_due(_conf(last_summary_on=date(2026, 12, 13)), depois)
    assert not service.summary_due(_conf(enabled=False), depois)
    assert not service.summary_due(_conf(events=["pedido.novo"]), depois)


def test_quantidade_sem_zeros_sobrando() -> None:
    assert [service._qty(Decimal(v)) for v in ("10.000", "1.500", "0", "2")] == [
        "10",
        "1.5",
        "0",
        "2",
    ]


def _evento() -> AutomationEvent:
    return AutomationEvent(
        id=uuid.uuid4(), type="teste", payload={"id": "x", "type": "teste"}, status="pendente"
    )


def _postar(handler: object, platform: service.Platform | None = None) -> str | None:
    async def go() -> str | None:
        transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
        async with httpx.AsyncClient(transport=transport) as http:
            return await service._post(
                http, platform or service.Platform("http://n8n/w", "segredo"), _evento()
            )

    return asyncio.run(go())


def test_entrega_envia_cabecalhos_assinados() -> None:
    vistos: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        vistos.append(request)
        return httpx.Response(204)

    assert _postar(handler) is None
    [r] = vistos
    ts = int(r.headers["X-Ordem-Timestamp"])
    assert abs(ts - datetime.now(UTC).timestamp()) < 60
    assert r.headers["X-Ordem-Assinatura"] == service.sign("segredo", ts, r.content)
    assert (r.headers["X-Ordem-Evento"], json.loads(r.content)["type"]) == ("teste", "teste")


def test_entrega_resume_o_erro_sem_dados() -> None:
    assert _postar(lambda _r: httpx.Response(500)) == "HTTP 500"
    assert _postar(lambda _r: httpx.Response(302)) == "HTTP 302"

    def cai(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusada")

    def demora(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento")

    assert _postar(cai) == "falha de conexão (ConnectError)"
    assert _postar(demora) == "sem resposta"
    sem_n8n = service.Platform(None, "segredo")
    assert not sem_n8n.ready
    assert _postar(lambda _r: httpx.Response(200), sem_n8n) == "n8n não configurado na plataforma"


def test_desiste_depois_de_24_horas() -> None:
    assert timedelta(hours=24) == service.GIVE_UP_AFTER


def test_fluxo_do_n8n_confere_os_mesmos_cabecalhos() -> None:
    """O fluxo versionado em infra/n8n precisa ler os cabeçalhos que a loja envia."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[3]
    fluxo = json.loads((raiz / "infra/n8n/avisos-da-loja.json").read_text(encoding="utf-8"))
    tipos = {n["type"] for n in fluxo["nodes"]}
    assert {"n8n-nodes-base.webhook", "n8n-nodes-base.crypto", "n8n-nodes-base.code"} <= tipos
    texto = json.dumps(fluxo)
    for cabecalho in (service.SIGNATURE_HEADER, "X-Ordem-Timestamp"):
        assert cabecalho.lower() in texto
    assert "const JANELA_S = 300;" in texto
