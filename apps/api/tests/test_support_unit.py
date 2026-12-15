"""Suporte padrão SysOrdem (SUP-001, ADR-0037): formatos e regras do serviço, sem banco."""

import asyncio
import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx2 as httpx
import pytest
from pydantic import ValidationError

from sysordem_api.support import service
from sysordem_api.support.schemas import SupportTicketCreate


def test_chamado_minimo_vale_com_o_relato() -> None:
    t = SupportTicketCreate(happened="  O pedido não salva  ")
    assert t.happened == "O pedido não salva"
    assert t.urgency == "normal"
    assert t.screen_code is None


def test_relato_e_obrigatorio_e_tem_tamanho_minimo() -> None:
    with pytest.raises(ValidationError):
        SupportTicketCreate()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        SupportTicketCreate(happened="   ok  ")


@pytest.mark.parametrize("code", ["ECO-PED-01", "PED-01", "ECO-SUP-03"])
def test_codigo_de_tela_valido(code: str) -> None:
    assert SupportTicketCreate(happened="Deu erro ao salvar", screen_code=code).screen_code == code


@pytest.mark.parametrize("code", ["ped-01", "PED", "ECO PED 01", "ECO-PED-01<script>", "A" * 30])
def test_codigo_de_tela_invalido(code: str) -> None:
    with pytest.raises(ValidationError):
        SupportTicketCreate(happened="Deu erro ao salvar", screen_code=code)


def test_rota_modelo_nao_aceita_consulta_nem_endereco_completo() -> None:
    SupportTicketCreate(happened="Deu erro ao salvar", screen_path="/painel/pedidos/[id]")
    for path in ("https://x.com/painel", "/painel?cpf=1", "painel/pedidos"):
        with pytest.raises(ValidationError):
            SupportTicketCreate(happened="Deu erro ao salvar", screen_path=path)


def test_urgencia_so_normal_ou_urgente() -> None:
    assert SupportTicketCreate(happened="Parou tudo aqui", urgency="urgente").urgency == "urgente"
    with pytest.raises(ValidationError):
        SupportTicketCreate(happened="Parou tudo aqui", urgency="altissima")  # type: ignore[arg-type]


# ---------- regras do serviço (sem banco) ----------


SEGREDO = "k" * 32
AGORA = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def _ticket(**kw: Any) -> Any:
    base: dict[str, Any] = {
        "id": uuid.UUID("00000000-0000-0000-0000-0000003f9a1c"),
        "tenant_id": uuid.uuid4(),
        "requester_id": uuid.uuid4(),
        "requester_name": "Caio",
        "requester_email": "caio@exemplo.com",
        "requester_role": "equipe",
        "tenant_label": "Ateliê A (cód. atelie-a)",
        "screen_code": "ECO-PED-01",
        "screen_name": "Pedidos",
        "screen_path": "/painel/pedidos",
        "app_version": "abc1234",
        "urgency": "normal",
        "did_what": "",
        "expected": "",
        "happened": "Não salva",
        "created_at": AGORA,
        "status": "novo",
        "central_ref": None,
        "reply": None,
        "replied_at": None,
        "resolved_at": None,
        "central_event_at": None,
        "unread": False,
        "updated_at": AGORA,
    }
    return SimpleNamespace(**(base | kw))


def test_central_so_fica_pronta_com_segredo_forte() -> None:
    assert service.Central("http://c/api", SEGREDO).ready
    assert not service.Central("http://c/api", "curto").ready
    assert not service.Central(None, SEGREDO).ready
    assert service.Central("http://c/api/", SEGREDO).tickets_url == "http://c/api/v1/tickets"


def test_assinatura_e_janela_de_300_segundos() -> None:
    body = b'{"a":1}'
    ts = str(int(AGORA.timestamp()))
    sig = service.sign(SEGREDO, ts, body)
    esperado = hmac.new(SEGREDO.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    assert sig == "sha256=" + esperado
    assert service.verify(SEGREDO, ts, sig, body, AGORA)
    assert service.verify(SEGREDO, ts, sig, body, AGORA + timedelta(seconds=300))
    assert not service.verify(SEGREDO, ts, sig, body, AGORA + timedelta(seconds=301))
    assert not service.verify(SEGREDO, ts, sig, b'{"a":2}', AGORA)
    assert not service.verify("x" * 32, ts, sig, body, AGORA)
    assert not service.verify("curto", ts, service.sign("curto", ts, body), body, AGORA)
    assert not service.verify(SEGREDO, None, sig, body, AGORA)
    assert not service.verify(SEGREDO, "12a", sig, body, AGORA)
    assert not service.verify(SEGREDO, ts, None, body, AGORA)


def test_espera_entre_tentativas() -> None:
    assert [service.wait_after(n).total_seconds() / 60 for n in range(1, 9)] == [
        1,
        2,
        4,
        8,
        16,
        32,
        60,
        60,
    ]


def test_corpo_do_chamado_segue_o_contrato_e_marca_urgencia() -> None:
    central = service.Central("http://c/api", SEGREDO, "ecommerce-prod")
    p = service.ticket_payload(_ticket(urgency="urgente"), central)
    assert p["schema"] == "sysordem.support.ticket/v1"
    assert (p["product"], p["instance"]) == ("sysordem-ecommerce", "ecommerce-prod")
    assert p["protocol"] == "ECO-3F9A1C"
    assert p["report"]["happened"] == "Urgente: Não salva"
    assert p["screen"]["label"] == "ECO-PED-01 · Pedidos"
    assert service.ticket_payload(_ticket(), central)["report"]["happened"] == "Não salva"


def test_link_do_whatsapp() -> None:
    tenant = SimpleNamespace(name="Ateliê A", slug="atelie-a")
    assert service.whatsapp_url(None, tenant, "Caio") is None  # type: ignore[arg-type]
    url = service.whatsapp_url("5511999990000", tenant, "Caio Equipe")  # type: ignore[arg-type]
    assert url is not None and url.startswith("https://wa.me/5511999990000?text=")
    assert "Ateli%C3%AA%20A" in url and "atelie-a" in url and "Caio%20Equipe" in url


def _ev(**kw: Any) -> service.CentralEvent:
    base = {
        "schema": "sysordem.support.event/v1",
        "event_id": "e1",
        "type": "status_changed",
        "ticket_id": str(uuid.uuid4()),
        "status": "IN_REVIEW",
        "occurred_at": AGORA.isoformat(),
    }
    return service.CentralEvent.model_validate(base | kw)


def test_evento_aplica_situacao_resposta_e_ignora_antigo() -> None:
    t = _ticket()
    assert service._apply(t, _ev(central_ref="CTR-1"), AGORA) == {
        "situacao": {"de": "novo", "para": "em_analise"}
    }
    assert (t.status, t.unread, t.central_ref) == ("em_analise", True, "CTR-1")
    t.unread = False
    depois = (AGORA + timedelta(minutes=1)).isoformat()
    mudou = service._apply(
        t, _ev(type="replied", status="RESOLVED", reply=" Ok ", occurred_at=depois), AGORA
    )
    assert mudou == {"situacao": {"de": "em_analise", "para": "resolvido"}, "resposta": True}
    assert (t.reply, t.resolved_at, t.unread) == ("Ok", AGORA, True)
    t.unread = False
    assert service._apply(t, _ev(status="NEW"), AGORA) == {}  # mais antigo: ignorado
    assert (t.status, t.unread) == ("resolvido", False)


def _post(status: int | None, body: Any = None) -> service.Outcome:
    def handler(request: httpx.Request) -> httpx.Response:
        if status is None:
            raise httpx.ConnectError("fora")
        return httpx.Response(status, json=body)

    async def go() -> service.Outcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            central = service.Central("http://c/api", SEGREDO)
            return await service._post(http, central, _ticket())

    return asyncio.run(go())


def test_resposta_da_central_decide_reenvio() -> None:
    assert _post(201, {"central_ref": "CTR-00001"}) == ("ok", "CTR-00001")
    assert _post(409, {"central_ref": "CTR-00001"}) == ("ok", "CTR-00001")
    assert _post(201, {"central_ref": "x" * 41}) == ("ok", None)
    for s in (408, 429, 500, 503):
        assert _post(s) == ("retry", f"HTTP {s}")
    for s in (400, 401, 403, 422):
        assert _post(s)[0] == "fail"
    assert _post(None) == ("retry", "falha de conexão (ConnectError)")
