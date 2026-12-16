"""Dashboard de gestão (DSH-001, ADR-0042) contra Postgres: somas, permissões e isolamento.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from conftest import Cenario
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

D = "/api/v1/dashboard"


def _ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _pedido(c: TestClient, itens: list[tuple[str, str]], **kw: Any) -> dict[str, Any]:
    body = {"items": [{"variant_id": v, "quantity": q} for v, q in itens], "close": True} | kw
    r = c.post("/api/v1/orders", json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    return _ok(r, 201)  # type: ignore[no-any-return]


@pytest.fixture
def loja(cenario: Cenario) -> dict[str, str]:
    """Camiseta a 50,00 (custo 30,00) com 10 em estoque; Boné a 20,00 sem custo e sem estoque."""
    bia = cenario.bia
    cam = _ok(
        bia.post("/api/v1/products", json={"name": "Camiseta", "price": "50.00", "cost": "30.00"}),
        201,
    )
    bone = _ok(bia.post("/api/v1/products", json={"name": "Boné", "price": "20.00"}), 201)
    ids = {"cam": cam["variants"][0]["id"], "bone": bone["variants"][0]["id"]}
    entrada = {"type": "entrada", "items": [{"variant_id": ids["cam"], "quantity": "10"}]}
    _ok(
        bia.post(
            "/api/v1/stock/movements",
            json=entrada,
            headers={"Idempotency-Key": "carga-inicial-painel"},
        ),
        201,
    )
    return ids


def test_somas_do_periodo(cenario: Cenario, loja: dict[str, str]) -> None:
    bia = cenario.bia
    # Venda 1: 2 camisetas (100,00) com 10,00 de desconto, Pix.
    p1 = _pedido(bia, [(loja["cam"], "2")], discount={"type": "amount", "value": "10.00"})
    _ok(bia.post(f"/api/v1/orders/{p1['id']}/confirm", json={"payment_method": "pix"}))
    # Venda 2: 1 camiseta (50,00), dinheiro.
    p2 = _pedido(bia, [(loja["cam"], "1")])
    _ok(bia.post(f"/api/v1/orders/{p2['id']}/confirm", json={"payment_method": "dinheiro"}))
    # Aguardando pagamento: não é venda. Cancelado: conta em cancelamentos.
    _pedido(bia, [(loja["cam"], "1")])
    p4 = _pedido(bia, [(loja["cam"], "1")])
    _ok(bia.post(f"/api/v1/orders/{p4['id']}/cancel", json={"reason": "Cliente desistiu"}))

    d = _ok(bia.get(D, params={"periodo": "7d"}))
    r = d["resumo"]
    assert r["vendas"]["valor"] == 2
    assert r["faturamento_bruto"]["valor"] == "150.00"
    assert r["descontos"]["valor"] == "10.00"
    assert r["receita_liquida"]["valor"] == "140.00"
    assert r["ticket_medio"]["valor"] == "70.00"
    assert r["cancelamentos"]["valor"] == 1
    assert r["custo"]["valor"] == "90.00"  # 3 x 30,00
    assert r["margem_estimada"]["valor"] == "50.00"
    assert r["custo_cobertura_pct"] == 100.0
    assert r["receita_liquida"]["comparacao"]["variacao_pct"] is None  # sem base anterior
    assert len(d["por_dia"]) == 7
    assert sum(Decimal(p["receita"]) for p in d["por_dia"]) == Decimal("140.00")
    assert {f["chave"]: f["vendas"] for f in d["por_pagamento"]} == {"pix": 1, "dinheiro": 1}
    assert d["produtos_top"][0]["nome"] == "Camiseta"
    assert sum(c["vendas"] for c in d["calor_semana_hora"]) == 2
    op = d["operacao"]
    assert (op["aguardando_pagamento"], op["a_separar"]) == (1, 2)
    est = d["estoque"]
    assert est["variantes_ativas"] == 2 and est["zeradas"] == 1  # boné sem estoque
    assert Decimal(est["valor_em_estoque"]) == Decimal("7") * Decimal("30.00")  # 10 - 3 vendidas


def test_equipe_nao_ve_custo_nem_valor_em_estoque(cenario: Cenario, loja: dict[str, str]) -> None:
    p = _pedido(cenario.caio, [(loja["cam"], "1")])
    _ok(cenario.caio.post(f"/api/v1/orders/{p['id']}/confirm", json={"payment_method": "pix"}))
    d = _ok(cenario.caio.get(D))
    r = d["resumo"]
    assert r["receita_liquida"]["valor"] == "50.00"
    assert (r["custo"], r["margem_estimada"], r["margem_pct"]) == (None, None, None)
    assert d["estoque"]["valor_em_estoque"] is None
    assert d["produtos_top"][0]["margem_pct"] is None


def test_outra_empresa_nao_entra_na_conta(cenario: Cenario, loja: dict[str, str]) -> None:
    p = _pedido(cenario.bia, [(loja["cam"], "2")])
    _ok(cenario.bia.post(f"/api/v1/orders/{p['id']}/confirm", json={"payment_method": "pix"}))
    d = _ok(cenario.dani.get(D))
    assert d["resumo"]["vendas"]["valor"] == 0
    assert d["resumo"]["receita_liquida"]["valor"] == "0.00"
    assert d["produtos_top"] == [] and d["estoque"]["variantes_ativas"] == 0


def test_periodo_invalido(cenario: Cenario) -> None:
    assert cenario.bia.get(D, params={"periodo": "1ano"}).status_code == 422
