"""PDV: validações de entrada do caixa e da venda rápida (POS-001, ADR-0035)."""

import uuid
from typing import Any

import pytest
from pydantic import ValidationError

from sysordem_api.pos.schemas import MovementIn, PosPaymentIn, PosSaleIn, SessionOpenIn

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
