"""Automações contra Postgres (AUT-001, ADR-0036): configuração, caixa de saída na mesma
transação, entrega assinada pelo worker, novas tentativas, estoque baixo e resumo do dia.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import asyncio
import hashlib
import hmac
import json
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sysordem_api import jobs
from sysordem_api.automations import router as automations_router
from sysordem_api.automations import service as automations
from sysordem_api.config import Settings
from sysordem_api.db import make_engine, make_sessionmaker
from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

CFG = "/api/v1/automation-settings"
EVT = "/api/v1/automation-events"
URL = "http://n8n.teste/webhook/ordem"
SEGREDO = "segredo-de-ensaio"
LIGADO = {"enabled": True, "notify_email": "Avisos@Loja.com"}


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


def _produto(c: TestClient, estoque: str = "10") -> str:
    p = _ok(c.post("/api/v1/products", json={"name": "Camiseta", "price": "50.00"}), 201)
    vid: str = p["variants"][0]["id"]
    entrada = {"type": "entrada", "items": [{"variant_id": vid, "quantity": estoque}]}
    key = {"Idempotency-Key": f"carga-{uuid.uuid4()}"}
    _ok(c.post("/api/v1/stock/movements", json=entrada, headers=key), 201)
    return vid


def _pedido(c: TestClient, vid: str, qtd: str = "2", **kw: Any) -> dict[str, Any]:
    body = {"items": [{"variant_id": vid, "quantity": qtd}], "close": True} | kw
    r = c.post("/api/v1/orders", json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    return _ok(r, 201)  # type: ignore[no-any-return]


def _eventos(engine: Engine, tenant: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT type, status, attempts, last_error, payload FROM automation_events"
                " WHERE tenant_id = :t ORDER BY seq"
            ),
            {"t": tenant},
        ).mappings()
        return [dict(r) for r in rows]


def _rodar(
    settings: Settings, fn: Callable[[async_sessionmaker[AsyncSession]], Awaitable[Any]]
) -> Any:
    """Roda como o worker roda: papel da API, sujeito ao RLS."""

    async def go() -> Any:
        engine = make_engine(settings.database_url.get_secret_value())
        try:
            return await fn(make_sessionmaker(engine))
        finally:
            await engine.dispose()

    return asyncio.run(go())


class N8nFalso:
    """Recebe os eventos, confere a assinatura e responde com `status`."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.recebidos: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        corpo = request.content
        ts = request.headers["X-Ordem-Timestamp"]
        esperado = hmac.new(SEGREDO.encode(), f"{ts}.".encode() + corpo, hashlib.sha256)
        assert request.headers["X-Ordem-Assinatura"] == "sha256=" + esperado.hexdigest()
        dados = json.loads(corpo)
        assert request.headers["X-Ordem-Id"] == dados["id"]
        assert request.headers["X-Ordem-Evento"] == dados["type"]
        self.recebidos.append(dados)
        return httpx.Response(self.status)


def _worker(
    settings: Settings, n8n: N8nFalso, platform: automations.Platform | None = None
) -> jobs.AutomationRunResult:
    async def fn(maker: async_sessionmaker[AsyncSession]) -> jobs.AutomationRunResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(n8n.handler)) as http:
            return await jobs.run_automations(
                maker, http, platform or automations.Platform(URL, SEGREDO)
            )

    return _rodar(settings, fn)  # type: ignore[no-any-return]


def test_configuracao_permissoes_auditoria_e_isolamento(
    cenario: Cenario, sync_engine: Engine
) -> None:
    padrao = _ok(cenario.caio.get(CFG))  # equipe vê
    assert (padrao["enabled"], padrao["platform_ready"], padrao["updated_at"]) == (
        False,
        False,
        None,
    )
    assert padrao["events"] == [
        "pedido.novo",
        "pagamento.confirmado",
        "estoque.baixo",
        "resumo.diario",
    ]
    _erro(cenario.caio.put(CFG, json=LIGADO), 403, "sem_permissao")
    _erro(cenario.bia.put(CFG, json={"enabled": True}), 422, "dados_invalidos")

    salvo = _ok(cenario.bia.put(CFG, json=LIGADO | {"events": ["estoque.baixo", "pedido.novo"]}))
    assert salvo["notify_email"] == "avisos@loja.com"
    assert salvo["events"] == ["pedido.novo", "estoque.baixo"]  # ordem fixa
    assert salvo["updated_by"] == cenario.ids["bia"]
    _ok(cenario.bia.put(CFG, json=LIGADO | {"events": ["estoque.baixo", "pedido.novo"]}))
    assert _ok(cenario.ana.get(CFG))["enabled"] is True

    # Outra empresa não vê nem herda a configuração de A.
    assert _ok(cenario.dani.get(CFG))["enabled"] is False
    assert _ok(cenario.dani.get(EVT))["items"] == []

    with sync_engine.connect() as conn:
        auditoria = conn.execute(
            text(
                "SELECT changes FROM audit_log WHERE tenant_id = :t"
                " AND action = 'automacoes.alteradas'"
            ),
            {"t": cenario.a},
        ).all()
    assert len(auditoria) == 1  # salvar igual de novo não audita
    assert "notify_email" not in auditoria[0][0] and auditoria[0][0]["email_alterado"] is True
    assert "avisos@loja.com" not in json.dumps(auditoria[0][0])


def test_eventos_gravados_na_transacao_da_venda(cenario: Cenario, sync_engine: Engine) -> None:
    vid = _produto(cenario.bia)
    _pedido(cenario.bia, vid)  # desligado: nada grava
    assert _eventos(sync_engine, cenario.a) == []

    _ok(cenario.bia.put(CFG, json=LIGADO | {"events": ["pedido.novo", "pagamento.confirmado"]}))
    cliente = _ok(
        cenario.bia.post(
            "/api/v1/customers",
            json={"name": "Maria Cliente", "document": "529.982.247-25"},
        ),
        201,
    )
    pedido = _pedido(cenario.caio, vid, "3", customer_id=cliente["id"])
    _ok(cenario.caio.post(f"/api/v1/orders/{pedido['id']}/confirm", json={"payment_method": "pix"}))
    eventos = _eventos(sync_engine, cenario.a)
    assert [(e["type"], e["status"]) for e in eventos] == [
        ("pedido.novo", "pendente"),
        ("pagamento.confirmado", "pendente"),
    ]
    novo = eventos[0]["payload"]
    assert novo["tenant"] == {"id": cenario.a, "name": "Ateliê A"}
    assert novo["notify_email"] == "avisos@loja.com"
    assert novo["data"] == {
        "order_id": pedido["id"],
        "number": pedido["number"],
        "channel": pedido["channel"],
        "total": "150.00",
        "items": "3",
    }
    assert eventos[1]["payload"]["data"]["payment_method"] == "pix"
    texto = json.dumps([e["payload"] for e in eventos], ensure_ascii=False)
    # Sem dado pessoal do cliente (o CPF inteiro: pedaços dele podem aparecer num UUID aleatório).
    assert "Maria" not in texto and "529.982.247-25" not in texto and "52998224725" not in texto

    # Pedido recusado (sem estoque) não deixa aviso: o evento cai junto com a transação.
    r = cenario.bia.post(
        "/api/v1/orders",
        json={"items": [{"variant_id": vid, "quantity": "999"}], "close": True},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code >= 400
    assert len(_eventos(sync_engine, cenario.a)) == 2

    pagina = _ok(cenario.caio.get(EVT, params={"limit": 1}))
    assert [i["type"] for i in pagina["items"]] == ["pagamento.confirmado"]
    seguinte = _ok(cenario.caio.get(EVT, params={"cursor": pagina["next_cursor"]}))
    assert [i["type"] for i in seguinte["items"]] == ["pedido.novo"]
    assert seguinte["next_cursor"] is None
    assert _ok(cenario.caio.get(EVT, params={"status": "entregue"}))["items"] == []
    _erro(cenario.caio.get(EVT, params={"cursor": "lixo"}), 422, "cursor_invalido")
    assert _eventos(sync_engine, cenario.b) == []


def test_entrega_assinada_novas_tentativas_e_desistencia(
    cenario: Cenario, settings: Settings, sync_engine: Engine
) -> None:
    _ok(cenario.bia.put(CFG, json=LIGADO | {"events": ["pedido.novo"]}))
    _ok(cenario.dani.put(CFG, json=LIGADO | {"events": ["pedido.novo"]}))
    _pedido(cenario.bia, _produto(cenario.bia))
    _pedido(cenario.dani, _produto(cenario.dani))

    fora = N8nFalso(status=500)
    r = _worker(settings, fora)
    assert (r.delivered, r.retried, r.failed) == (0, 2, 0)
    [ev] = _eventos(sync_engine, cenario.a)
    assert (ev["status"], ev["attempts"], ev["last_error"]) == ("pendente", 1, "HTTP 500")
    r = _worker(settings, fora)  # ainda esperando a próxima tentativa: não tenta de novo
    assert (r.delivered, r.retried) == (0, 0)

    with sync_engine.begin() as conn:  # dono do banco: adianta o relógio
        conn.execute(
            text("UPDATE automation_events SET next_attempt_at = now() - interval '1 second'")
        )
    n8n = N8nFalso()
    r = _worker(settings, n8n)
    assert (r.delivered, r.retried, r.failed) == (2, 0, 0)
    assert {d["tenant"]["name"] for d in n8n.recebidos} == {"Ateliê A", "Brechó B"}
    [ev] = _eventos(sync_engine, cenario.a)
    assert (ev["status"], ev["attempts"], ev["last_error"]) == ("entregue", 2, None)
    assert _ok(cenario.bia.get(EVT))["items"][0]["delivered_at"] is not None

    # Depois de 24 horas tentando, desiste.
    _pedido(cenario.bia, _produto(cenario.bia))
    with sync_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE automation_events SET created_at = now() - interval '25 hours'"
                " WHERE status = 'pendente'"
            )
        )
    r = _worker(settings, fora)
    assert r.failed == 1
    assert _eventos(sync_engine, cenario.a)[-1]["status"] == "falhou"

    # Sem n8n na plataforma, o pendente não fica esperando para sempre.
    _pedido(cenario.bia, _produto(cenario.bia))
    r = _worker(settings, n8n, automations.Platform(None, None))
    assert r.failed == 1 and len(n8n.recebidos) == 2
    assert _eventos(sync_engine, cenario.a)[-1]["last_error"] == "n8n não configurado na plataforma"


def test_estoque_baixo_so_avisa_ao_cruzar_o_limite(
    cenario: Cenario, settings: Settings, sync_engine: Engine
) -> None:
    _ok(cenario.bia.put(CFG, json=LIGADO | {"events": ["estoque.baixo"], "low_stock_threshold": 2}))
    vid = _produto(cenario.bia, "10")
    _produto(cenario.bia, "1")  # já começa abaixo: avisa uma vez
    n8n = N8nFalso()
    assert _worker(settings, n8n).queued == 1

    _pedido(cenario.bia, vid, "8")  # reserva: disponível cai para 2
    assert _worker(settings, n8n).queued == 1
    assert _worker(settings, n8n).queued == 0  # continua baixo: não repete
    baixo = [d for d in n8n.recebidos if d["data"]["variant_id"] == vid]
    assert len(baixo) == 1
    assert baixo[0]["data"] | {"variant_id": None} == {
        "variant_id": None,
        "sku": baixo[0]["data"]["sku"],
        "product": "Camiseta",
        "options": None,
        "available": "2",
        "threshold": 2,
    }

    entrada = {"type": "entrada", "items": [{"variant_id": vid, "quantity": "5"}]}
    key = {"Idempotency-Key": f"carga-{uuid.uuid4()}"}
    _ok(cenario.bia.post("/api/v1/stock/movements", json=entrada, headers=key), 201)
    assert _worker(settings, n8n).queued == 0  # subiu: sai da lista
    _pedido(cenario.bia, vid, "5")  # cruzou de novo
    assert _worker(settings, n8n).queued == 1
    assert _eventos(sync_engine, cenario.b) == []


def test_resumo_do_dia_uma_vez_por_dia(
    cenario: Cenario, settings: Settings, sync_engine: Engine
) -> None:
    _ok(cenario.bia.put(CFG, json=LIGADO | {"events": ["resumo.diario"], "daily_summary_hour": 0}))
    vid = _produto(cenario.bia)
    pedido = _pedido(cenario.bia, vid, "2")
    _ok(cenario.bia.post(f"/api/v1/orders/{pedido['id']}/confirm", json={"payment_method": "pix"}))
    _pedido(cenario.bia, vid, "1")
    _pedido(cenario.dani, _produto(cenario.dani))  # outra empresa não entra na conta

    n8n = N8nFalso()
    assert _worker(settings, n8n).queued == 1
    assert _worker(settings, n8n).queued == 0  # já mandou hoje
    [resumo] = n8n.recebidos
    assert resumo["type"] == "resumo.diario"
    dados = resumo["data"]
    assert (dados["new_orders"], dados["confirmed_orders"], dados["confirmed_total"]) == (
        2,
        1,
        "100.00",
    )
    assert (dados["pos_sales"], dados["cancelled_orders"]) == (0, 0)


def test_evento_de_teste(
    cenario: Cenario, monkeypatch: pytest.MonkeyPatch, sync_engine: Engine
) -> None:
    teste = "/api/v1/automation-settings/test"
    _erro(cenario.bia.post(teste), 409, "automacao_indisponivel")  # plataforma sem n8n
    monkeypatch.setattr(automations_router, "_pronta", lambda _s: True)
    _erro(cenario.bia.post(teste), 409, "automacao_desligada")
    _erro(cenario.caio.post(teste), 403, "sem_permissao")
    _ok(cenario.bia.put(CFG, json=LIGADO))
    ev = _ok(cenario.bia.post(teste), 201)
    assert (ev["type"], ev["status"], ev["attempts"]) == ("teste", "pendente", 0)
    assert [e["type"] for e in _eventos(sync_engine, cenario.a)] == ["teste"]


def test_migracao_0021_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _ok(cenario.bia.put(CFG, json=LIGADO))
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0020")
    try:
        with sync_engine.connect() as conn:
            for tabela in ("automation_settings", "automation_events", "automation_low_stock"):
                assert conn.scalar(text(f"SELECT to_regclass('{tabela}')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.bia.get(CFG))["enabled"] is False
