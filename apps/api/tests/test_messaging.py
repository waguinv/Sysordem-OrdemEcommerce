"""WhatsApp por link (MSG-001, ADR-0027): configuração, mensagem do pedido e isolamento."""

import uuid
from typing import Any
from urllib.parse import unquote

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

P = "/api/v1/products"
C = "/api/v1/customers"
PED = "/api/v1/orders"
CFG = "/api/v1/messaging-settings"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


def _pedido(c: Any, variant: str, **kw: Any) -> dict[str, Any]:
    body = {"items": [{"variant_id": variant, "quantity": "2"}]} | kw
    r = c.post(PED, json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    return _ok(r, 201)  # type: ignore[no-any-return]


@pytest.fixture
def produto(cenario: Cenario) -> str:
    p = _ok(cenario.bia.post(P, json={"name": "Camiseta", "price": "50.00"}), 201)
    variante: str = p["variants"][0]["id"]
    entrada = {"type": "entrada", "items": [{"variant_id": variante, "quantity": "10"}]}
    r = cenario.bia.post(
        "/api/v1/stock/movements", json=entrada, headers={"Idempotency-Key": "carga-inicial"}
    )
    _ok(r, 201)
    return variante


def test_configuracao_do_whatsapp_da_loja(cenario: Cenario, sync_engine: Engine) -> None:
    bia, caio = cenario.bia, cenario.caio
    vazio = {"whatsapp_number": None, "mode": "link", "official_api_available": False}
    assert _ok(caio.get(CFG)) == vazio
    _erro(caio.patch(CFG, json={"whatsapp_number": "11987654321"}), 403, "sem_permissao")
    _erro(bia.patch(CFG, json={"whatsapp_number": "1234"}), 422, "dados_invalidos")
    salvo = _ok(bia.patch(CFG, json={"whatsapp_number": "+55 (11) 98765-4321"}))
    assert salvo["whatsapp_number"] == "11987654321"
    assert _ok(bia.patch(CFG, json={}))["whatsapp_number"] == "11987654321"  # nada muda
    assert _ok(caio.get(CFG))["whatsapp_number"] == "11987654321"
    assert _ok(bia.patch(CFG, json={"whatsapp_number": None})) == vazio
    with sync_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT changes FROM audit_log WHERE tenant_id = :t"
                " AND action = 'mensagens.configuracao_alterada' ORDER BY occurred_at"
            ),
            {"t": cenario.a},
        ).all()
    assert [r.changes for r in rows] == [
        {"whatsapp_number": "alterado"},
        {"whatsapp_number": "removido"},
    ]
    # A outra empresa não vê o número da primeira.
    _ok(bia.patch(CFG, json={"whatsapp_number": "11987654321"}))
    assert _ok(cenario.dani.get(CFG)) == vazio


def test_mensagem_do_pedido_para_o_cliente(cenario: Cenario, produto: str) -> None:
    bia, caio = cenario.bia, cenario.caio
    cli = _ok(bia.post(C, json={"name": "Maria Lima", "phone": "(11) 98765-4321"}), 201)
    p = _pedido(caio, produto, customer_id=cli["id"], close=True)
    msg = _ok(caio.get(f"{PED}/{p['id']}/whatsapp"))
    assert msg["mode"] == "link" and msg["to"] == "5511987654321"
    assert msg["text"].startswith("Olá, Maria! Aqui é da Ateliê A.")
    assert f"Pedido nº {p['number']}" in msg["text"]
    assert "• 2x Camiseta: R$ 100,00" in msg["text"]
    assert "Total: R$ 100,00" in msg["text"]
    assert "Aguardando pagamento até" in msg["text"]
    assert msg["url"].startswith("https://wa.me/5511987654321?text=")
    assert unquote(msg["url"].split("?text=", 1)[1]) == msg["text"]

    # Com marca publicada, a mensagem sai no nome da marca.
    marca = {
        "display_name": "Ateliê da Ana",
        "color_primary": "#1b5e20",
        "color_secondary": "#00a888",
    }
    _ok(bia.put("/api/v1/brand/draft", json=marca))
    _ok(bia.post("/api/v1/brand/publish"), 201)
    texto = _ok(caio.get(f"{PED}/{p['id']}/whatsapp"))["text"]
    assert texto.startswith("Olá, Maria! Aqui é da Ateliê da Ana.")


def test_pedido_sem_telefone_ou_de_outra_empresa(cenario: Cenario, produto: str) -> None:
    caio, dani = cenario.caio, cenario.dani
    sem_cliente = _pedido(caio, produto)
    _erro(caio.get(f"{PED}/{sem_cliente['id']}/whatsapp"), 409, "cliente_sem_telefone")
    cli = _ok(cenario.bia.post(C, json={"name": "João"}), 201)
    sem_fone = _pedido(caio, produto, customer_id=cli["id"])
    _erro(caio.get(f"{PED}/{sem_fone['id']}/whatsapp"), 409, "cliente_sem_telefone")
    _erro(caio.get(f"{PED}/{uuid.uuid4()}/whatsapp"), 404, "pedido_nao_encontrado")
    # Outra empresa não acha o pedido.
    _erro(dani.get(f"{PED}/{sem_cliente['id']}/whatsapp"), 404, "pedido_nao_encontrado")


def test_protecoes_no_banco(cenario: Cenario, app_engine: Engine) -> None:
    contexto = "SELECT set_config('app.tenant_id', :t, true)"
    with app_engine.begin() as conn:
        conn.execute(text(contexto), {"t": cenario.a})
        conn.execute(
            text(
                "INSERT INTO messaging_settings (tenant_id, whatsapp_number, updated_at)"
                " VALUES (:t, '11987654321', now())"
            ),
            {"t": cenario.a},
        )
    with app_engine.begin() as conn:  # a outra empresa não lê nem grava na linha da primeira
        conn.execute(text(contexto), {"t": cenario.b})
        assert conn.scalar(text("SELECT count(*) FROM messaging_settings")) == 0
        with pytest.raises(DBAPIError, match="row-level security"):
            conn.execute(
                text("INSERT INTO messaging_settings (tenant_id, updated_at) VALUES (:t, now())"),
                {"t": cenario.a},
            )
    for sql in (
        "UPDATE messaging_settings SET whatsapp_number = '0123456789'",
        "UPDATE messaging_settings SET mode = 'api'",
    ):
        with app_engine.begin() as conn, pytest.raises(DBAPIError, match="ck_messaging"):
            conn.execute(text(contexto), {"t": cenario.a})
            conn.execute(text(sql))


def test_migracao_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _ok(cenario.bia.patch(CFG, json={"whatsapp_number": "11987654321"}))
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0012")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('messaging_settings')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.bia.get(CFG))["whatsapp_number"] is None
    _ok(cenario.bia.patch(CFG, json={"whatsapp_number": "11987654321"}))
