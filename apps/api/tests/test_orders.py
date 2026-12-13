"""Pedidos: orçamento, fechamento com reserva, confirmação, expedição e cancelamento
(ORD-001, ADR-0022) contra Postgres.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

pytestmark = pytest.mark.integration

A = "/api/v1/catalog/attributes"
P = "/api/v1/products"
S = "/api/v1/stock"
C = "/api/v1/customers"
PED = "/api/v1/orders"
CFG = "/api/v1/order-settings"
CPF = "529.982.247-25"
ENDERECO = {
    "zip_code": "01310-100",
    "street": "Av. Paulista",
    "number": "1000",
    "district": "Bela Vista",
    "city": "São Paulo",
    "state": "SP",
}


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code
    return body


def _post(c: TestClient, body: dict[str, Any], key: str | None = None) -> httpx.Response:
    return c.post(PED, json=body, headers={"Idempotency-Key": key or str(uuid.uuid4())})


def _pedido(c: TestClient, *itens: tuple[str, str], **kw: Any) -> dict[str, Any]:
    body = {"items": [{"variant_id": v, "quantity": q} for v, q in itens]} | kw
    return _ok(_post(c, body), 201)  # type: ignore[no-any-return]


def _acao(c: TestClient, pedido: dict[str, Any], acao: str, **body: Any) -> httpx.Response:
    return c.post(f"{PED}/{pedido['id']}/{acao}", json=body or None)


def _sem_tarefa(engine: Engine, pedido: dict[str, Any]) -> None:
    """Simula pedido confirmado antes da expedição existir (sem tarefa, ADR-0030): só esses
    avançam à mão para `em_separacao` e `embalado`."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "DELETE FROM fulfillment_items WHERE task_id IN "
                "(SELECT id FROM fulfillment_tasks WHERE order_id = :o)"
            ),
            {"o": pedido["id"]},
        )
        conn.execute(text("DELETE FROM fulfillment_tasks WHERE order_id = :o"), {"o": pedido["id"]})


def _saldo(c: TestClient, sku: str) -> tuple[Decimal, Decimal]:
    page = _ok(c.get(f"{S}/balances", params={"limit": 100}))
    item = next(i for i in page["items"] if i["sku"] == sku)
    return Decimal(item["on_hand"]), Decimal(item["reserved"])


def _auditoria(engine: Engine, tenant: str, acao: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT entity_id, changes, reason FROM audit_log"
                " WHERE tenant_id = :t AND action = :a ORDER BY occurred_at"
            ),
            {"t": tenant, "a": acao},
        )
        return [dict(r._mapping) for r in rows]


@pytest.fixture
def loja(cenario: Cenario) -> dict[str, str]:
    """Camiseta P/M a 50,00 (custo 30,00) com 10 de cada; Tecido a 20,00 o kg sem custo e sem
    estoque. Devolve SKU → variant_id."""
    bia = cenario.bia
    vals = [{"value": v} for v in ("P", "M")]
    tam = _ok(bia.post(A, json={"name": "Tamanho", "values": vals}), 201)
    grade = [{"attribute_id": tam["id"], "value_ids": [v["id"] for v in tam["values"]]}]
    cam = _ok(
        bia.post(P, json={"name": "Camiseta", "price": "50.00", "cost": "30.00", "grade": grade}),
        201,
    )
    tecido = _ok(bia.post(P, json={"name": "Tecido", "price": "20.00", "unit": "kg"}), 201)
    ids = {v["sku"]: v["id"] for v in cam["variants"]}
    ids["TECIDO"] = tecido["variants"][0]["id"]
    ids["_camiseta"] = cam["id"]
    entrada = {
        "type": "entrada",
        "items": [{"variant_id": ids[s], "quantity": "10"} for s in ("1-P", "1-M")],
    }
    _ok(bia.post(f"{S}/movements", json=entrada, headers={"Idempotency-Key": "carga-inicial"}), 201)
    return ids


# ---------- orçamento ----------


def test_orcamento_nao_reserva_e_recalcula_o_preco(
    cenario: Cenario, loja: dict[str, str], sync_engine: Engine
) -> None:
    bia = cenario.bia
    p = _pedido(bia, (loja["1-P"], "2"), (loja["TECIDO"], "1.5"))
    assert (p["number"], p["status"], p["channel"], p["prices_locked"]) == (
        1,
        "rascunho",
        "balcao",
        False,
    )
    assert [(i["sku"], i["options"], i["unit_price"], i["total"]) for i in p["items"]] == [
        ("1-P", "P", "50.00", "100.00"),
        ("2", "", "20.00", "30.00"),
    ]
    assert (p["subtotal"], p["total"], p["expires_at"]) == ("130.00", "130.00", None)
    assert [(h["from_status"], h["to_status"]) for h in p["history"]] == [(None, "rascunho")]
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("0"))  # nada reservado
    # Preço de hoje a cada leitura.
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE product_variants SET price = 60 WHERE id = :v"), {"v": loja["1-P"]}
        )
    assert _ok(bia.get(f"{PED}/{p['id']}"))["total"] == "150.00"
    # Listagem: rascunho sem total travado.
    resumo = _ok(bia.get(PED))["items"][0]
    assert (resumo["number"], resumo["item_count"], resumo["total"]) == (1, 2, None)


def test_orcamento_editavel_e_fechado_nao(cenario: Cenario, loja: dict[str, str]) -> None:
    bia = cenario.bia
    p = _pedido(bia, (loja["1-P"], "1"))
    novo = _ok(
        bia.patch(
            f"{PED}/{p['id']}",
            json={
                "items": [{"variant_id": loja["1-M"], "quantity": "3"}],
                "discount": {"type": "amount", "value": "10.00"},
                "shipping_amount": "15.00",
                "notes": "Embrulhar para presente",
            },
        )
    )
    assert [(i["sku"], i["quantity"]) for i in novo["items"]] == [("1-M", "3.000")]
    assert novo["discount"] == {"type": "amount", "value": "10.00", "amount": "10.00"}
    assert (novo["subtotal"], novo["shipping_amount"], novo["total"]) == (
        "150.00",
        "15.00",
        "155.00",
    )
    _erro(bia.patch(f"{PED}/{p['id']}", json={"items": None}), 422, "dados_invalidos")
    fechado = _ok(_acao(bia, p, "close"))
    assert fechado["status"] == "aguardando_pagamento"
    _erro(bia.patch(f"{PED}/{p['id']}", json={"notes": "x"}), 409, "pedido_fechado")
    # Fechar de novo devolve o mesmo, sem reservar duas vezes.
    assert _ok(_acao(bia, p, "close"))["total"] == fechado["total"]
    assert _saldo(bia, "1-M") == (Decimal("10"), Decimal("3"))


# ---------- fechamento ----------


def test_fechar_trava_preco_copia_cliente_e_reserva(
    cenario: Cenario, loja: dict[str, str], sync_engine: Engine
) -> None:
    bia = cenario.bia
    cli = _ok(
        bia.post(
            C,
            json={"name": "Maria Lima", "phone": "11987654321", "addresses": [ENDERECO]},
        ),
        201,
    )
    p = _pedido(
        bia,
        (loja["1-P"], "2"),
        customer_id=cli["id"],
        channel="whatsapp",
        delivery={"method": "entrega", "address_id": cli["addresses"][0]["id"]},
        shipping_amount="12.50",
        close=True,
    )
    assert (p["status"], p["prices_locked"], p["total"]) == (
        "aguardando_pagamento",
        True,
        "112.50",
    )
    assert p["customer"]["name"] == "Maria Lima" and p["customer"]["id"] == cli["id"]
    assert p["delivery"]["address"]["zip_code"] == "01310100"
    validade = datetime.fromisoformat(p["expires_at"]) - datetime.now(UTC)
    assert timedelta(hours=23, minutes=55) < validade <= timedelta(hours=24)  # WhatsApp: 24 h
    assert [(h["from_status"], h["to_status"]) for h in p["history"]] == [
        (None, "rascunho"),
        ("rascunho", "aguardando_pagamento"),
    ]
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("2"))
    # Preço e cadastro mudam depois: o pedido não.
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE product_variants SET price = 99 WHERE id = :v"), {"v": loja["1-P"]}
        )
    _ok(bia.patch(f"{C}/{cli['id']}", json={"name": "Maria Lima Souza", "addresses": []}))
    visto = _ok(bia.get(f"{PED}/{p['id']}"))
    assert (visto["total"], visto["items"][0]["unit_price"]) == ("112.50", "50.00")
    assert visto["customer"]["name"] == "Maria Lima"
    assert visto["delivery"]["address"]["street"] == "Av. Paulista"
    assert len(_auditoria(sync_engine, cenario.a, "pedido.fechado")) == 1


def test_numero_sequencial_e_idempotencia(cenario: Cenario, loja: dict[str, str]) -> None:
    bia = cenario.bia
    body = {"items": [{"variant_id": loja["1-P"], "quantity": "1"}], "close": True}
    primeiro = _ok(_post(bia, body, key="pedido-balcao-0001"), 201)
    # Reenvio (rede caiu): o mesmo pedido, sem reservar de novo.
    reenvio = _ok(_post(bia, body, key="pedido-balcao-0001"), 200)
    assert reenvio["id"] == primeiro["id"] and reenvio["number"] == 1
    assert _saldo(bia, "1-P")[1] == Decimal("1")
    outro = body | {"items": [{"variant_id": loja["1-P"], "quantity": "2"}]}
    _erro(_post(bia, outro, key="pedido-balcao-0001"), 409, "chave_idempotencia_reutilizada")
    assert _pedido(bia, (loja["1-M"], "1"))["number"] == 2
    # Erro de validação não gasta número.
    _erro(
        _post(bia, {"items": [{"variant_id": str(uuid.uuid4()), "quantity": "1"}]}),
        404,
        "variante_nao_encontrada",
    )
    assert _pedido(bia, (loja["1-M"], "1"))["number"] == 3
    _erro(bia.post(PED, json=body), 422, "dados_invalidos")  # sem Idempotency-Key


def test_fechar_recusa_sem_estoque_fracionado_ou_inativo(
    cenario: Cenario, loja: dict[str, str]
) -> None:
    bia = cenario.bia
    falta = _erro(
        _post(bia, {"items": [{"variant_id": loja["1-P"], "quantity": "11"}], "close": True}),
        409,
        "saldo_insuficiente",
    )
    assert falta["details"][0]["variant_id"] == loja["1-P"]
    _erro(
        _post(bia, {"items": [{"variant_id": loja["1-P"], "quantity": "1.5"}]}),
        422,
        "quantidade_fracionada",
    )
    rascunho = _pedido(bia, (loja["1-M"], "1"))
    _ok(bia.patch(f"{P}/{loja['_camiseta']}", json={"status": "inativo"}))
    # O rascunho continua legível (preço do catálogo); fechar é que recusa.
    assert _ok(bia.get(f"{PED}/{rascunho['id']}"))["items"][0]["unit_price"] == "50.00"
    _erro(_acao(bia, rascunho, "close"), 409, "variante_inativa")
    entrega_sem_endereco = {
        "items": [{"variant_id": loja["1-P"], "quantity": "1"}],
        "delivery": {"method": "entrega"},
    }
    _erro(_post(bia, entrega_sem_endereco), 422, "dados_invalidos")


def test_dois_fechamentos_da_ultima_peca(cenario: Cenario, loja: dict[str, str]) -> None:
    """Concorrência: duas vendas ao mesmo tempo não vendem acima do estoque (cenário 3)."""
    ana, bia = cenario.ana, cenario.bia
    saida = {
        "type": "saida",
        "reason": "Ajuste para o teste",
        "items": [{"variant_id": loja["1-P"], "quantity": "9"}],
    }
    _ok(bia.post(f"{S}/movements", json=saida, headers={"Idempotency-Key": "saida-teste"}), 201)
    p1 = _pedido(bia, (loja["1-P"], "1"))
    p2 = _pedido(ana, (loja["1-P"], "1"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = pool.map(lambda x: _acao(x[0], x[1], "close"), [(bia, p1), (ana, p2)])
    assert sorted([r1.status_code, r2.status_code]) == [200, 409]
    assert _saldo(bia, "1-P") == (Decimal("1"), Decimal("1"))


# ---------- desconto e custo ----------


def test_equipe_da_desconto_ate_o_limite(cenario: Cenario, loja: dict[str, str]) -> None:
    caio, bia = cenario.caio, cenario.bia
    base = {"items": [{"variant_id": loja["1-P"], "quantity": "2"}], "close": True}
    ok = _ok(_post(caio, base | {"discount": {"type": "percent", "value": "10"}}), 201)
    assert (ok["discount"]["amount"], ok["total"]) == ("10.00", "90.00")
    acima = _erro(
        _post(caio, base | {"discount": {"type": "amount", "value": "15.00"}}),  # 15%
        409,
        "desconto_acima_do_limite",
    )
    assert acima["details"] == {"limit": "10.00"}
    # Administradora passa do limite; a empresa pode subir o limite da equipe.
    _ok(_post(bia, base | {"discount": {"type": "percent", "value": "15"}}), 201)
    _erro(caio.patch(CFG, json={"team_discount_limit": "20"}), 403, "sem_permissao")
    cfg = _ok(bia.patch(CFG, json={"team_discount_limit": "20"}))
    assert cfg == {
        "team_discount_limit": "20.00",
        "pending_minutes_online": 30,
        "pending_minutes_manual": 1440,
    }
    _ok(_post(caio, base | {"discount": {"type": "amount", "value": "15.00"}}), 201)
    _erro(
        _post(bia, base | {"discount": {"type": "amount", "value": "100.01"}}),
        409,
        "desconto_maior_que_subtotal",
    )


def test_abaixo_do_custo_so_o_dono(cenario: Cenario, loja: dict[str, str]) -> None:
    # Camiseta: preço 50, custo 30. Desconto de 45% → 27,50 por peça.
    base = {
        "items": [{"variant_id": loja["1-P"], "quantity": "1"}],
        "discount": {"type": "percent", "value": "45"},
        "close": True,
    }
    _erro(_post(cenario.bia, base), 409, "abaixo_do_custo")
    assert _ok(_post(cenario.ana, base), 201)["total"] == "27.50"
    # Item sem custo cadastrado não entra na conta.
    sem_custo = base | {"items": [{"variant_id": loja["TECIDO"], "quantity": "1"}]}
    _erro(_post(cenario.bia, sem_custo), 409, "saldo_insuficiente")  # passou pelo custo


# ---------- confirmação, expedição, cancelamento ----------


def test_confirmar_baixa_o_estoque_e_expedicao_so_avanca(
    cenario: Cenario, loja: dict[str, str], sync_engine: Engine
) -> None:
    caio = cenario.caio
    entrega = {"method": "entrega", "address": ENDERECO}
    p = _pedido(caio, (loja["1-P"], "2"), delivery=entrega, close=True)
    _erro(_acao(caio, p, "status", to="em_separacao"), 409, "transicao_invalida")  # sem pagamento
    conf = _ok(_acao(caio, p, "confirm", payment_method="pix", note="Pix recebido 14h"))
    assert (conf["status"], conf["payment_method"], conf["expires_at"]) == (
        "confirmado",
        "pix",
        None,
    )
    assert _saldo(caio, "1-P") == (Decimal("8"), Decimal("0"))
    # Confirmar de novo (webhook repetido) não baixa duas vezes.
    _ok(_acao(caio, p, "confirm", payment_method="pix"))
    assert _saldo(caio, "1-P") == (Decimal("8"), Decimal("0"))
    _erro(_acao(caio, p, "status", to="entregue"), 409, "transicao_invalida")  # entrega
    # Com tarefa de expedição, separar e embalar é pela expedição (ADR-0030).
    _erro(_acao(caio, p, "status", to="em_separacao"), 409, "use_a_expedicao")
    _sem_tarefa(sync_engine, p)
    for estado in ("em_separacao", "embalado", "despachado", "entregue"):
        assert _ok(_acao(caio, p, "status", to=estado))["status"] == estado
    _erro(_acao(caio, p, "status", to="despachado"), 409, "transicao_invalida")
    final = _ok(_acao(caio, p, "status", to="entregue"))  # mesmo estado: devolve
    assert [h["to_status"] for h in final["history"]] == [
        "rascunho",
        "aguardando_pagamento",
        "confirmado",
        "em_separacao",
        "embalado",
        "despachado",
        "entregue",
    ]
    assert len(_auditoria(sync_engine, cenario.a, "pedido.avancado")) == 4
    # Retirada no balcão: direto para entregue.
    balcao = _pedido(caio, (loja["1-M"], "1"), close=True)
    _ok(_acao(caio, balcao, "confirm", payment_method="dinheiro"))
    assert _ok(_acao(caio, balcao, "status", to="entregue"))["status"] == "entregue"


def test_cancelar_libera_ou_estorna(
    cenario: Cenario, loja: dict[str, str], sync_engine: Engine
) -> None:
    bia, caio = cenario.bia, cenario.caio
    antes = _pedido(caio, (loja["1-P"], "3"), close=True)
    _erro(_acao(caio, antes, "cancel", reason="Cliente desistiu"), 403, "sem_permissao")
    _erro(_acao(bia, antes, "cancel"), 422, "dados_invalidos")  # motivo obrigatório
    cancelado = _ok(_acao(bia, antes, "cancel", reason="Cliente desistiu"))
    assert cancelado["status"] == "cancelado"
    assert cancelado["history"][-1]["reason"] == "Cliente desistiu"
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("0"))  # reserva liberada
    _ok(_acao(bia, antes, "cancel", reason="De novo"))  # repetir devolve
    _erro(_acao(caio, antes, "confirm", payment_method="pix"), 409, "transicao_invalida")

    pago = _pedido(caio, (loja["1-P"], "2"), close=True)
    _ok(_acao(caio, pago, "confirm", payment_method="cartao_credito"))
    tarefa = _ok(caio.get(f"{PED}/{pago['id']}/fulfillment"))
    _ok(caio.post(f"/api/v1/fulfillment/tasks/{tarefa['id']}/start-picking", json={}))
    assert _ok(caio.get(f"{PED}/{pago['id']}"))["status"] == "em_separacao"
    assert _saldo(bia, "1-P") == (Decimal("8"), Decimal("0"))
    _ok(_acao(bia, pago, "cancel", reason="Peça com defeito"))
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("0"))  # estorno da venda
    with sync_engine.connect() as conn:
        tipos = (
            conn.execute(
                text("SELECT type FROM stock_movements WHERE source_id = :o ORDER BY created_at"),
                {"o": pago["id"]},
            )
            .scalars()
            .all()
        )
    assert tipos == ["venda", "estorno"]
    _ok(_acao(bia, pago, "cancel", reason="De novo"))
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("0"))  # não estorna duas vezes

    despachado = _pedido(caio, (loja["1-M"], "1"), close=True)
    _ok(_acao(caio, despachado, "confirm", payment_method="pix"))
    _sem_tarefa(sync_engine, despachado)
    for estado in ("em_separacao", "embalado", "despachado"):
        _ok(_acao(caio, despachado, "status", to=estado))
    _erro(_acao(bia, despachado, "cancel", reason="Tarde demais"), 409, "transicao_invalida")
    assert len(_auditoria(sync_engine, cenario.a, "pedido.cancelado")) == 2


def test_prazo_vencido_cancela_pelo_sistema(
    cenario: Cenario, loja: dict[str, str], sync_engine: Engine
) -> None:
    bia = cenario.bia
    p = _pedido(bia, (loja["1-P"], "4"), close=True)
    outro = _pedido(bia, (loja["1-M"], "1"), close=True)
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE orders SET expires_at = now() - interval '1 minute' WHERE tenant_id = :t"),
            {"t": cenario.a},
        )
    _erro(_acao(bia, p, "confirm", payment_method="pix"), 409, "pedido_vencido")
    visto = _ok(bia.get(f"{PED}/{p['id']}"))
    assert visto["status"] == "cancelado"
    ultimo = visto["history"][-1]
    assert (ultimo["by"], ultimo["reason"]) == (None, "Prazo de pagamento vencido")
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("0"))
    # A listagem já mostra o outro cancelado e libera a reserva dele.
    status = {i["number"]: i["status"] for i in _ok(bia.get(PED))["items"]}
    assert status == {p["number"]: "cancelado", outro["number"]: "cancelado"}
    assert _saldo(bia, "1-M") == (Decimal("10"), Decimal("0"))


# ---------- leitura, documento e anonimização ----------


def test_cpf_mascarado_para_quem_nao_tem_permissao(cenario: Cenario, loja: dict[str, str]) -> None:
    cli = _ok(cenario.bia.post(C, json={"name": "Rita", "document": CPF}), 201)
    p = _pedido(cenario.caio, (loja["1-P"], "1"), customer_id=cli["id"])
    assert (p["customer"]["document"], p["customer"]["document_masked"]) == (
        "***.982.247-**",
        True,
    )
    visto = _ok(cenario.bia.get(f"{PED}/{p['id']}"))["customer"]
    assert (visto["document"], visto["document_masked"]) == ("52998224725", False)


def test_listagem_filtra_busca_e_pagina(cenario: Cenario, loja: dict[str, str]) -> None:
    bia = cenario.bia
    cli = _ok(bia.post(C, json={"name": "Joana Prado"}), 201)
    for _ in range(3):
        _pedido(bia, (loja["1-P"], "1"))
    joana = _pedido(bia, (loja["1-M"], "1"), customer_id=cli["id"], close=True)
    assert [i["number"] for i in _ok(bia.get(PED))["items"]] == [4, 3, 2, 1]
    assert [i["number"] for i in _ok(bia.get(PED, params={"q": "joana"}))["items"]] == [4]
    assert [i["number"] for i in _ok(bia.get(PED, params={"q": "#2"}))["items"]] == [2]
    filtro = {"status": "aguardando_pagamento", "customer_id": cli["id"]}
    assert [i["id"] for i in _ok(bia.get(PED, params=filtro))["items"]] == [joana["id"]]
    pg1 = _ok(bia.get(PED, params={"limit": 3}))
    pg2 = _ok(bia.get(PED, params={"limit": 3, "cursor": pg1["next_cursor"]}))
    assert [i["number"] for i in pg2["items"]] == [1] and pg2["next_cursor"] is None
    _erro(bia.get(PED, params={"cursor": "lixo"}), 422, "cursor_invalido")


def test_anonimizar_cliente_apaga_a_copia_nos_pedidos(
    cenario: Cenario, loja: dict[str, str]
) -> None:
    ana, bia = cenario.ana, cenario.bia
    cli = _ok(bia.post(C, json={"name": "Lia", "document": CPF, "addresses": [ENDERECO]}), 201)
    entrega = {"method": "entrega", "address_id": cli["addresses"][0]["id"]}
    p = _pedido(bia, (loja["1-P"], "1"), customer_id=cli["id"], delivery=entrega, close=True)
    anon = f"{C}/{cli['id']}/anonymize"
    em_andamento = _erro(
        ana.post(anon, json={"reason": "Pedido do titular"}), 409, "cliente_com_pedido_em_andamento"
    )
    assert em_andamento["details"] == {"orders": 1}
    _ok(_acao(bia, p, "cancel", reason="Cancelado para anonimizar"))
    _ok(ana.post(anon, json={"reason": "Pedido do titular"}))
    visto = _ok(ana.get(f"{PED}/{p['id']}"))
    assert visto["customer"] == {
        "id": None,
        "name": "Cliente anonimizado",
        "document": None,
        "document_masked": False,
        "phone": None,
        "email": None,
    }
    assert visto["delivery"] == {"method": "entrega", "address": None}
    assert visto["total"] == "50.00"  # valores e itens ficam
    # Novo pedido não aceita o cliente anonimizado.
    _erro(
        _post(
            bia, {"items": [{"variant_id": loja["1-P"], "quantity": "1"}], "customer_id": cli["id"]}
        ),
        404,
        "cliente_nao_encontrado",
    )


# ---------- isolamento ----------


def test_outra_empresa_nao_ve_nem_usa(cenario: Cenario, loja: dict[str, str]) -> None:
    bia, dani = cenario.bia, cenario.dani
    cli = _ok(bia.post(C, json={"name": "Cliente de A"}), 201)
    p = _pedido(bia, (loja["1-P"], "1"), customer_id=cli["id"], close=True)
    _erro(dani.get(f"{PED}/{p['id']}"), 404, "pedido_nao_encontrado")
    for acao, corpo in (
        ("close", {}),
        ("confirm", {"payment_method": "pix"}),
        ("status", {"to": "em_separacao"}),
        ("cancel", {"reason": "Tentativa"}),
    ):
        _erro(_acao(dani, p, acao, **corpo), 404, "pedido_nao_encontrado")
    _erro(dani.patch(f"{PED}/{p['id']}", json={"notes": "x"}), 404, "pedido_nao_encontrado")
    assert _ok(dani.get(PED))["items"] == []
    _erro(
        _post(dani, {"items": [{"variant_id": loja["1-P"], "quantity": "1"}]}),
        404,
        "variante_nao_encontrada",
    )
    bone = _ok(dani.post(P, json={"name": "Boné", "price": "30.00"}), 201)["variants"][0]["id"]
    _erro(
        _post(dani, {"items": [{"variant_id": bone, "quantity": "1"}], "customer_id": cli["id"]}),
        404,
        "cliente_nao_encontrado",
    )
    # A mesma chave de idempotência em outra empresa é outro pedido; numeração própria.
    body = {"items": [{"variant_id": bone, "quantity": "1"}]}
    assert _ok(_post(dani, body, key="chave-repetida-1"), 201)["number"] == 1
    assert (
        _ok(
            _post(
                bia,
                {"items": [{"variant_id": loja["1-P"], "quantity": "1"}]},
                key="chave-repetida-1",
            ),
            201,
        )["number"]
        == 2
    )
    # A continua como estava.
    assert _ok(bia.get(f"{PED}/{p['id']}"))["status"] == "aguardando_pagamento"


def test_rls_isola_pedidos_no_banco(
    cenario: Cenario, loja: dict[str, str], app_engine: Engine
) -> None:
    _pedido(cenario.bia, (loja["1-P"], "1"), close=True)
    _ok(cenario.bia.patch(CFG, json={"pending_minutes_manual": 60}))
    with app_engine.begin() as conn:
        conn.execute(
            text(
                "SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"
            ),
            {"u": cenario.ids["dani"], "t": cenario.b},
        )
        for tabela in ("orders", "order_items", "order_events", "order_settings"):
            assert conn.execute(text(f"SELECT count(*) FROM {tabela}")).scalar_one() == 0  # noqa: S608


def test_banco_recusa_pedido_inconsistente(
    cenario: Cenario, loja: dict[str, str], sync_engine: Engine
) -> None:
    p = _pedido(cenario.bia, (loja["1-P"], "2"), close=True)
    with sync_engine.connect() as conn:
        for sql in (
            "UPDATE orders SET total = total + 1 WHERE id = :o",  # conta não fecha
            "UPDATE orders SET status = 'pago' WHERE id = :o",
            "UPDATE orders SET status = 'confirmado' WHERE id = :o",  # sem forma de pagamento
            "UPDATE orders SET reservation_id = NULL WHERE id = :o",  # fechado sem reserva
            "UPDATE order_items SET unit_price = NULL WHERE order_id = :o",  # cópia pela metade
            "UPDATE order_items SET quantity = 0 WHERE order_id = :o",
        ):
            with pytest.raises(Exception, match="violates"), conn.begin():
                conn.execute(text(sql), {"o": p["id"]})
    assert _ok(cenario.bia.get(f"{PED}/{p['id']}"))["total"] == "100.00"
