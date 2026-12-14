"""PDV: validações de entrada do caixa e da venda rápida (POS-001, ADR-0035)."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from sysordem_api.pos.schemas import MovementIn, PosPaymentIn, PosSaleIn, SessionOpenIn
from sysordem_api.pos.service import PosError, expected_cash, order_payment_method, settle

V1, V2 = str(uuid.uuid4()), str(uuid.uuid4())


def _venda(**kw: Any) -> PosSaleIn:
    body: dict[str, Any] = {"items": [{"variant_id": V1, "quantity": "1"}], "payments": []}
    return PosSaleIn.model_validate(body | kw)


def test_pagamentos_validos() -> None:
    venda = _venda(
        payments=[
            {"method": "dinheiro", "amount": "50.00"},
            {"method": "cartao_credito", "amount": "30.00", "installments": 3, "nsu": "123456"},
            {"method": "pix", "amount": "10.00"},
        ]
    )
    assert [p.method for p in venda.payments] == ["dinheiro", "cartao_credito", "pix"]


@pytest.mark.parametrize(
    "pagamento",
    [
        {"method": "dinheiro", "amount": "0.00"},
        {"method": "dinheiro", "amount": 10},  # número JSON: perde centavos
        {"method": "pix", "amount": "10.00", "installments": 2},
        {"method": "cartao_debito", "amount": "10.00", "installments": 2},
        {"method": "dinheiro", "amount": "10.00", "nsu": "123"},
        {"method": "cartao_credito", "amount": "10.00", "installments": 13},
        {"method": "cartao_credito", "amount": "10.00", "nsu": "12 34"},
        {"method": "cheque", "amount": "10.00"},
    ],
)
def test_pagamento_invalido(pagamento: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PosPaymentIn.model_validate(pagamento)


def test_venda_invalida() -> None:
    with pytest.raises(ValidationError, match="dinheiro numa linha"):
        _venda(
            payments=[
                {"method": "dinheiro", "amount": "10.00"},
                {"method": "dinheiro", "amount": "5.00"},
            ]
        )
    with pytest.raises(ValidationError, match="mesma variante"):
        _venda(items=[{"variant_id": V1, "quantity": "1"}, {"variant_id": V1, "quantity": "2"}])
    with pytest.raises(ValidationError):
        _venda(payments=[{"method": "pix", "amount": "1.00"}] * 6)
    with pytest.raises(ValidationError):
        _venda(items=[])
    with pytest.raises(ValidationError):
        _venda(payments=None)
    # O total é do backend: um "total" enviado pelo frontend é ignorado.
    venda = PosSaleIn.model_validate(
        {"items": [{"variant_id": V2, "quantity": "1"}], "payments": [], "total": "1.00"}
    )
    assert "total" not in venda.model_dump()


def test_caixa_e_movimentos() -> None:
    assert SessionOpenIn.model_validate({"opening_amount": "0.00"}).opening_amount == 0
    MovementIn.model_validate({"kind": "sangria", "amount": "100.00", "reason": "depósito"})
    for ruim in (
        {"kind": "sangria", "amount": "0.00", "reason": "depósito"},
        {"kind": "venda", "amount": "10.00", "reason": "depósito"},
        {"kind": "suprimento", "amount": "10.00", "reason": "x"},
        {"kind": "suprimento", "amount": "10.00"},
    ):
        with pytest.raises(ValidationError):
            MovementIn.model_validate(ruim)


# ---------- pagamentos e troco (regra pura) ----------


def _pg(method: str, amount: str, **kw: Any) -> PosPaymentIn:
    return PosPaymentIn.model_validate({"method": method, "amount": amount} | kw)


def _erro_pdv(total: str, *pagamentos: PosPaymentIn) -> PosError:
    with pytest.raises(PosError) as e:
        settle(Decimal(total), list(pagamentos))
    return e.value


def test_dinheiro_com_troco() -> None:
    linhas, troco = settle(Decimal("100.00"), [_pg("dinheiro", "150.00")])
    assert troco == Decimal("50.00")
    (linha,) = linhas
    assert (linha.amount, linha.received, linha.change) == (
        Decimal("100.00"),
        Decimal("150.00"),
        Decimal("50.00"),
    )
    assert order_payment_method(linhas) == "dinheiro"


def test_varias_formas_dinheiro_cobre_o_resto() -> None:
    linhas, troco = settle(
        Decimal("100.00"),
        [_pg("cartao_credito", "60.00", installments=2), _pg("dinheiro", "50.00")],
    )
    assert troco == Decimal("10.00")
    assert [(lin.method, lin.amount) for lin in linhas] == [
        ("cartao_credito", Decimal("60.00")),
        ("dinheiro", Decimal("40.00")),
    ]
    assert linhas[0].received is None and linhas[0].change is None
    assert order_payment_method(linhas) == "misto"


def test_pagamento_exato_sem_dinheiro() -> None:
    linhas, troco = settle(Decimal("100.00"), [_pg("pix", "40.00"), _pg("cartao_debito", "60.00")])
    assert troco == 0 and sum(lin.amount for lin in linhas) == Decimal("100.00")


def test_total_zero_sem_pagamento() -> None:
    linhas, troco = settle(Decimal("0.00"), [])
    assert linhas == [] and troco == 0
    assert order_payment_method(linhas) == "outro"


def test_pagamentos_que_nao_fecham() -> None:
    falta = _erro_pdv("100.00", _pg("pix", "60.00"))
    assert (falta.code, falta.details) == (
        "pagamento_incompleto",
        {"total": "100.00", "missing": "40.00"},
    )
    falta = _erro_pdv("100.00", _pg("pix", "50.00"), _pg("dinheiro", "30.00"))
    assert (falta.code, falta.details) == (
        "pagamento_incompleto",
        {"total": "100.00", "missing": "20.00"},
    )
    assert _erro_pdv("100.00", _pg("cartao_credito", "120.00")).code == (
        "pagamento_maior_que_o_total"
    )
    # Dinheiro quando nada falta seria só troco: recusado.
    assert _erro_pdv("100.00", _pg("pix", "100.00"), _pg("dinheiro", "10.00")).code == (
        "pagamento_maior_que_o_total"
    )
    assert _erro_pdv("10.00").code == "pagamento_incompleto"


def test_dinheiro_esperado_na_gaveta() -> None:
    somas = {
        ("venda", "dinheiro"): Decimal("100.00"),
        ("estorno", "dinheiro"): Decimal("30.00"),
        ("suprimento", "dinheiro"): Decimal("20.00"),
        ("sangria", "dinheiro"): Decimal("50.00"),
        ("venda", "pix"): Decimal("999.00"),  # Pix e cartão não entram na gaveta
    }
    assert expected_cash(Decimal("100.00"), somas) == Decimal("140.00")
    assert expected_cash(Decimal("80.00"), {}) == Decimal("80.00")
