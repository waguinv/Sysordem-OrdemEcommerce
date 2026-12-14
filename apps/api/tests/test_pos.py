"""PDV: caixa, venda rápida, troco, cancelamento e fechamento cego (POS-001, ADR-0035)
contra Postgres.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

A = "/api/v1/catalog/attributes"
P = "/api/v1/products"
S = "/api/v1/stock"
PED = "/api/v1/orders"
CX = "/api/v1/pos/session"
CXS = "/api/v1/pos/sessions"
VND = "/api/v1/pos/sales"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code
    return body


def _chave() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def _vender(
    c: TestClient, itens: list[tuple[str, str]], pagamentos: list[dict[str, Any]], **kw: Any
) -> httpx.Response:
    body = {
        "items": [{"variant_id": v, "quantity": q} for v, q in itens],
        "payments": pagamentos,
    } | kw
    return c.post(VND, json=body, headers=_chave())


def _dinheiro(valor: str) -> dict[str, str]:
    return {"method": "dinheiro", "amount": valor}


def _abrir(c: TestClient, troco: str = "100.00") -> dict[str, Any]:
    return _ok(c.post(CX, json={"opening_amount": troco}), 201)  # type: ignore[no-any-return]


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
    """Camiseta P/M a 50,00 (custo 30,00) com 10 de cada. Devolve SKU → variant_id."""
    bia = cenario.bia
    vals = [{"value": v} for v in ("P", "M")]
    tam = _ok(bia.post(A, json={"name": "Tamanho", "values": vals}), 201)
    grade = [{"attribute_id": tam["id"], "value_ids": [v["id"] for v in tam["values"]]}]
    cam = _ok(
        bia.post(P, json={"name": "Camiseta", "price": "50.00", "cost": "30.00", "grade": grade}),
        201,
    )
    ids = {v["sku"]: v["id"] for v in cam["variants"]}
    entrada = {
        "type": "entrada",
        "items": [{"variant_id": ids[s], "quantity": "10"} for s in ("1-P", "1-M")],
    }
    _ok(bia.post(f"{S}/movements", json=entrada, headers={"Idempotency-Key": "carga-pdv"}), 201)
    return ids


# ---------- fluxo do caixa ----------


def test_dia_de_caixa_completo(cenario: Cenario, loja: dict[str, str], sync_engine: Engine) -> None:
    caio, bia = cenario.caio, cenario.bia
    assert _ok(caio.get(CX)) is None
    _erro(_vender(caio, [(loja["1-P"], "1")], [_dinheiro("50.00")]), 409, "caixa_fechado")

    caixa = _abrir(caio)
    assert (caixa["number"], caixa["status"], caixa["opening_amount"]) == (1, "aberto", "100.00")
    assert caixa["expected_cash"] is None  # equipe: fechamento cego
    _erro(caio.post(CX, json={"opening_amount": "0.00"}), 409, "caixa_ja_aberto")

    # Venda em dinheiro com troco: baixa o estoque e já sai entregue.
    chave = _chave()
    body = {
        "items": [{"variant_id": loja["1-P"], "quantity": "2"}],
        "payments": [_dinheiro("150.00")],
    }
    v1 = _ok(caio.post(VND, json=body, headers=chave), 201)
    assert (v1["order"]["total"], v1["change"], v1["cancelled"]) == ("100.00", "50.00", False)
    assert (v1["order"]["status"], v1["order"]["channel"]) == ("entregue", "balcao")
    assert v1["order"]["payment_method"] == "dinheiro"
    assert v1["payments"] == [
        {
            "method": "dinheiro",
            "amount": "100.00",
            "received": "150.00",
            "change": "50.00",
            "installments": None,
            "nsu": None,
            "authorization": None,
            "note": None,
        }
    ]
    assert v1["session_number"] == 1
    assert _saldo(bia, "1-P") == (Decimal("8"), Decimal("0"))
    # Reenvio da mesma chave: a mesma venda, sem baixar de novo.
    again = _ok(caio.post(VND, json=body, headers=chave))
    assert again["order"]["id"] == v1["order"]["id"]
    assert _saldo(bia, "1-P") == (Decimal("8"), Decimal("0"))
    outro = body | {"payments": [_dinheiro("200.00")]}
    _erro(caio.post(VND, json=outro, headers=chave), 409, "chave_idempotencia_reutilizada")

    # Duas formas: crédito parcelado com NSU + Pix → "misto".
    pagamentos: list[dict[str, Any]] = [
        {"method": "cartao_credito", "amount": "30.00", "installments": 2, "nsu": "123456"},
        {"method": "pix", "amount": "20.00"},
    ]
    v2 = _ok(_vender(caio, [(loja["1-M"], "1")], pagamentos), 201)
    assert (v2["order"]["payment_method"], v2["change"]) == ("misto", "0.00")
    assert [(p["method"], p["amount"], p["installments"]) for p in v2["payments"]] == [
        ("cartao_credito", "30.00", 2),
        ("pix", "20.00", None),
    ]
    # O recibo pode ser lido de novo (reimpressão).
    assert _ok(caio.get(f"{VND}/{v2['order']['id']}")) == v2

    # Suprimento e sangria (idempotentes; sangria não passa do que há na gaveta).
    sup_key = _chave()
    sup = {"kind": "suprimento", "amount": "20.00", "reason": "troco extra"}
    m = _ok(caio.post(f"{CX}/movements", json=sup, headers=sup_key), 201)
    assert _ok(caio.post(f"{CX}/movements", json=sup, headers=sup_key))["id"] == m["id"]
    grande = {"kind": "sangria", "amount": "1000.00", "reason": "depósito"}
    falha = _erro(
        caio.post(f"{CX}/movements", json=grande, headers=_chave()),
        409,
        "sangria_maior_que_o_caixa",
    )
    assert not falha.get("details")  # sem o valor esperado: fechamento cego
    sangria = {"kind": "sangria", "amount": "50.00", "reason": "depósito no banco"}
    _ok(caio.post(f"{CX}/movements", json=sangria, headers=_chave()), 201)

    # Conferência: a administradora vê o esperado; a equipe não.
    aberto_caio = _ok(caio.get(CX))
    assert aberto_caio["sale_count"] == 2
    assert [aberto_caio[k] for k in ("expected_cash", "totals", "supplies")] == [None] * 3
    aberto_bia = _ok(bia.get(CX))
    # 100 de troco + 100 em dinheiro + 20 de suprimento - 50 de sangria.
    assert aberto_bia["expected_cash"] == "170.00"
    assert (aberto_bia["supplies"], aberto_bia["withdrawals"]) == ("20.00", "50.00")
    assert {t["method"]: t["net"] for t in aberto_bia["totals"]} == {
        "dinheiro": "100.00",
        "pix": "20.00",
        "cartao_credito": "30.00",
    }

    # Fechamento cego: a equipe informa o contado; a diferença fica gravada.
    fechar = {"session_id": caixa["id"], "counted_cash": "165.00", "note": "faltou moeda"}
    fechado = _ok(caio.post(f"{CX}/close", json=fechar))
    assert (fechado["status"], fechado["counted_cash"]) == ("fechado", "165.00")
    assert (fechado["expected_cash"], fechado["difference"]) == (None, None)
    assert _ok(caio.post(f"{CX}/close", json=fechar))["closed_at"] == fechado["closed_at"]
    assert _ok(caio.get(CX)) is None
    _erro(_vender(caio, [(loja["1-P"], "1")], [_dinheiro("50.00")]), 409, "caixa_fechado")

    lista = _ok(bia.get(CXS))
    assert [(s["number"], s["difference"], s["sale_count"]) for s in lista["items"]] == [
        (1, "-5.00", 2)
    ]
    detalhe = _ok(bia.get(f"{CXS}/{caixa['id']}"))
    assert (detalhe["expected_cash"], detalhe["difference"]) == ("170.00", "-5.00")
    assert [(m["kind"], m["method"], m["amount"]) for m in detalhe["movements"]] == [
        ("venda", "dinheiro", "100.00"),
        ("venda", "cartao_credito", "30.00"),
        ("venda", "pix", "20.00"),
        ("suprimento", "dinheiro", "20.00"),
        ("sangria", "dinheiro", "50.00"),
    ]
    assert detalhe["movements"][0]["order_number"] == v1["order"]["number"]
    fechou = _auditoria(sync_engine, cenario.a, "caixa.fechado")
    assert fechou[0]["changes"]["diferenca"] == "-5.00"
    assert fechou[0]["reason"] == "faltou moeda"
    assert len(_auditoria(sync_engine, cenario.a, "caixa.movimento")) == 2

    # Caixa novo ganha o número seguinte.
    assert _abrir(caio, "0.00")["number"] == 2


def test_pagamento_e_desconto_conferidos_no_backend(cenario: Cenario, loja: dict[str, str]) -> None:
    caio, bia = cenario.caio, cenario.bia
    _abrir(caio)
    pedidos_antes = len(_ok(bia.get(PED))["items"])
    falta = _erro(
        _vender(caio, [(loja["1-P"], "2")], [{"method": "pix", "amount": "60.00"}]),
        409,
        "pagamento_incompleto",
    )
    assert falta["details"] == {"total": "100.00", "missing": "40.00"}
    _erro(
        _vender(caio, [(loja["1-P"], "1")], [{"method": "cartao_debito", "amount": "70.00"}]),
        409,
        "pagamento_maior_que_o_total",
    )
    # Nada ficou pela metade: nem pedido, nem baixa de estoque.
    assert len(_ok(bia.get(PED))["items"]) == pedidos_antes
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("0"))

    # Desconto segue as regras do pedido: a equipe vai até 10%.
    desconto = {"discount": {"type": "percent", "value": "20"}}
    _erro(
        _vender(caio, [(loja["1-P"], "2")], [_dinheiro("80.00")], **desconto),
        409,
        "desconto_acima_do_limite",
    )
    v = _ok(_vender(bia, [(loja["1-P"], "2")], [_dinheiro("80.00")], **desconto), 201)
    assert (v["order"]["total"], v["change"]) == ("80.00", "0.00")
    _erro(_vender(caio, [(loja["1-P"], "11")], [_dinheiro("550.00")]), 409, "saldo_insuficiente")


def test_cancelar_venda_so_com_o_caixa_aberto(
    cenario: Cenario, loja: dict[str, str], sync_engine: Engine
) -> None:
    caio, bia = cenario.caio, cenario.bia
    caixa = _abrir(caio)
    v = _ok(
        _vender(
            caio,
            [(loja["1-P"], "1")],
            [{"method": "pix", "amount": "20.00"}, _dinheiro("50.00")],
        ),
        201,
    )
    assert v["change"] == "20.00"  # 30 em dinheiro, 20 de troco
    url = f"{VND}/{v['order']['id']}/cancel"
    _erro(caio.post(url, json={"reason": "cliente desistiu"}), 403, "sem_permissao")
    # O pedido entregue não cancela pela rota comum (ADR-0022).
    _erro(
        bia.post(f"{PED}/{v['order']['id']}/cancel", json={"reason": "errado"}),
        409,
        "transicao_invalida",
    )
    cancelada = _ok(bia.post(url, json={"reason": "cliente desistiu"}))
    assert cancelada["cancelled"] is True
    assert cancelada["order"]["status"] == "cancelado"
    assert _saldo(bia, "1-P") == (Decimal("10"), Decimal("0"))  # voltou ao estoque
    assert _ok(bia.post(url, json={"reason": "de novo"}))["cancelled"] is True  # idempotente

    aberto = _ok(bia.get(CX))
    assert aberto["expected_cash"] == "100.00"  # o dinheiro da venda saiu
    assert aberto["sale_count"] == 0
    assert {t["method"]: (t["sales"], t["reversals"], t["net"]) for t in aberto["totals"]} == {
        "dinheiro": ("30.00", "30.00", "0.00"),
        "pix": ("20.00", "20.00", "0.00"),
    }
    assert len(_auditoria(sync_engine, cenario.a, "caixa.venda_cancelada")) == 1

    # Depois de fechar o caixa, vira devolução (P1): não cancela.
    v2 = _ok(_vender(caio, [(loja["1-M"], "1")], [_dinheiro("50.00")]), 201)
    _ok(caio.post(f"{CX}/close", json={"session_id": caixa["id"], "counted_cash": "150.00"}))
    _erro(
        bia.post(f"{VND}/{v2['order']['id']}/cancel", json={"reason": "tarde demais"}),
        409,
        "caixa_da_venda_fechado",
    )
    assert _saldo(bia, "1-M") == (Decimal("9"), Decimal("0"))


def test_permissoes_e_isolamento(cenario: Cenario, loja: dict[str, str]) -> None:
    caio, bia, dani = cenario.caio, cenario.bia, cenario.dani
    caixa = _abrir(caio)
    v = _ok(_vender(caio, [(loja["1-P"], "1")], [_dinheiro("50.00")]), 201)
    # Equipe não vê o histórico nem os detalhes do caixa.
    _erro(caio.get(CXS), 403, "sem_permissao")
    _erro(caio.get(f"{CXS}/{caixa['id']}"), 403, "sem_permissao")
    _erro(bia.get(f"{CXS}/{uuid.uuid4()}"), 404, "caixa_nao_encontrado")
    _erro(bia.get(f"{VND}/{uuid.uuid4()}"), 404, "venda_nao_encontrada")
    # Pedido comum não é venda do PDV.
    comum = _ok(
        bia.post(
            PED,
            json={"items": [{"variant_id": loja["1-M"], "quantity": "1"}]},
            headers=_chave(),
        ),
        201,
    )
    _erro(bia.get(f"{VND}/{comum['id']}"), 404, "venda_nao_encontrada")

    # Outra empresa: não vê o caixa nem as vendas de A, e tem o próprio caixa.
    assert _ok(dani.get(CX)) is None
    _erro(dani.get(f"{CXS}/{caixa['id']}"), 404, "caixa_nao_encontrado")
    _erro(dani.get(f"{VND}/{v['order']['id']}"), 404, "venda_nao_encontrada")
    _erro(
        dani.post(f"{VND}/{v['order']['id']}/cancel", json={"reason": "invasão"}),
        404,
        "venda_nao_encontrada",
    )
    _erro(
        dani.post(f"{CX}/close", json={"session_id": caixa["id"], "counted_cash": "0.00"}),
        404,
        "caixa_nao_encontrado",
    )
    _erro(_vender(dani, [(loja["1-P"], "1")], [_dinheiro("50.00")]), 409, "caixa_fechado")
    caixa_b = _abrir(dani, "10.00")
    assert caixa_b["number"] == 1
    _erro(
        _vender(dani, [(loja["1-P"], "1")], [_dinheiro("50.00")]),
        404,
        "variante_nao_encontrada",
    )
    assert [s["number"] for s in _ok(dani.get(CXS))["items"]] == [1]
    assert _ok(bia.get(CX))["id"] == caixa["id"]


def test_dois_abrindo_ao_mesmo_tempo(cenario: Cenario) -> None:
    bia, caio = cenario.bia, cenario.caio
    with ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = pool.map(lambda c: c.post(CX, json={"opening_amount": "50.00"}), [bia, caio])
    assert sorted([r1.status_code, r2.status_code]) == [201, 409]


def test_migracao_0020_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _abrir(cenario.caio)
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0019")
    try:
        with sync_engine.connect() as conn:
            for tabela in ("cash_sessions", "pos_sales", "cash_movements"):
                assert conn.scalar(text(f"SELECT to_regclass('{tabela}')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.caio.get(CX)) is None
