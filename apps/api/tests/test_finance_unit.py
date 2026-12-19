"""Regras puras do financeiro (FIN-001, ADR-0046), sem banco."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from sysordem_api.finance.schemas import FinEntryCreate, FinEntryUpdate, FinPaymentIn
from sysordem_api.finance.service import FinanceError, apply_payment, is_overdue, remaining_of
from sysordem_api.tenants.permissions import Permission, permissions_for

D = Decimal
CONTRATO = Path(__file__).resolve().parents[3] / "packages" / "api-contract" / "openapi.json"


def _conta(**kw: object) -> FinEntryCreate:
    base: dict[str, object] = {
        "kind": "pagar",
        "description": "Aluguel",
        "installments": [{"due_date": "2027-01-10", "amount": "100.00"}],
    }
    return FinEntryCreate.model_validate(base | kw)


def test_baixa_parcial_total_e_acima_do_saldo() -> None:
    assert apply_payment(D("100.00"), D("0.00"), D("40.00")) == (D("40.00"), "aberta")
    assert apply_payment(D("100.00"), D("40.00"), D("60.00")) == (D("100.00"), "paga")
    with pytest.raises(FinanceError) as e:
        apply_payment(D("100.00"), D("40.00"), D("60.01"))
    assert e.value.code == "valor_maior_que_o_saldo"
    assert e.value.details == {"remaining": "60.00"}


def test_saldo_e_vencida() -> None:
    assert remaining_of(D("100.00"), D("30.00"), "aberta") == D("70.00")
    assert remaining_of(D("100.00"), D("0.00"), "cancelada") == D("0.00")
    hoje = date(2027, 1, 10)
    assert is_overdue("aberta", date(2027, 1, 9), hoje)
    assert not is_overdue("aberta", hoje, hoje)  # vence hoje ainda não está vencida
    assert not is_overdue("paga", date(2027, 1, 1), hoje)


def test_conta_valida_parcelas_e_pessoa() -> None:
    c = _conta(description="  Luz   de janeiro ", document="  ", notes=" nota ")
    assert (c.description, c.document, c.notes) == ("Luz de janeiro", None, "nota")
    with pytest.raises(ValidationError, match="ordem"):
        _conta(
            installments=[
                {"due_date": "2027-02-10", "amount": "1.00"},
                {"due_date": "2027-01-10", "amount": "1.00"},
            ]
        )
    with pytest.raises(ValidationError, match="cliente"):
        _conta(customer_id="0b9c3c1e-9a8e-4c8e-8f43-2b7a4f1e6c11")
    with pytest.raises(ValidationError, match="fornecedor"):
        _conta(kind="receber", supplier_id="0b9c3c1e-9a8e-4c8e-8f43-2b7a4f1e6c11")
    with pytest.raises(ValidationError):
        _conta(installments=[{"due_date": "2027-01-10", "amount": 10}])  # número, não texto
    with pytest.raises(ValidationError):
        _conta(installments=[{"due_date": "2027-01-10", "amount": "-1.00"}])
    with pytest.raises(ValidationError):
        _conta(installments=[{"due_date": "2027-01-10", "amount": "1.00"}] * 37)
    with pytest.raises(ValidationError, match="permitido"):
        _conta(
            installments=[
                {"due_date": "2027-01-10", "amount": "9999999999.99"},
                {"due_date": "2027-01-11", "amount": "0.01"},
            ]
        )
    with pytest.raises(ValidationError):
        _conta(description="   ")


def test_alterar_e_baixa() -> None:
    assert FinEntryUpdate.model_validate({"notes": None}).model_dump(exclude_unset=True) == {
        "notes": None
    }
    with pytest.raises(ValidationError):
        FinEntryUpdate.model_validate({"description": None})
    with pytest.raises(ValidationError):
        FinPaymentIn.model_validate({"amount": "0.00", "paid_on": "2027-01-01", "method": "pix"})
    with pytest.raises(ValidationError):
        FinPaymentIn.model_validate({"amount": "1.00", "paid_on": "2027-01-01", "method": "cheque"})


def test_permissoes_do_financeiro() -> None:
    novas = {
        Permission.FINANCEIRO_VER,
        Permission.FINANCEIRO_LANCAR,
        Permission.FINANCEIRO_ESTORNAR,
    }
    assert novas <= permissions_for("dono")
    assert novas <= permissions_for("administrador")
    assert not novas & permissions_for("equipe")


def test_contrato_tem_as_rotas_e_nomes_proprios() -> None:
    spec = json.loads(CONTRATO.read_text(encoding="utf-8"))
    paths = spec["paths"]
    for p in (
        "/api/v1/finance/summary",
        "/api/v1/finance/categories",
        "/api/v1/finance/installments",
        "/api/v1/finance/installments/{installment_id}",
        "/api/v1/finance/installments/{installment_id}/payments",
        "/api/v1/finance/entries",
        "/api/v1/finance/entries/{entry_id}",
        "/api/v1/finance/entries/{entry_id}/cancel",
        "/api/v1/finance/payments/{payment_id}/reverse",
    ):
        assert p in paths, p
    nomes = spec["components"]["schemas"]
    assert "FinEntryCreate" in nomes and "FinInstallmentPage" in nomes
    # Sem choque de nomes com outro módulo (o nome viraria o caminho do módulo).
    assert not [n for n in nomes if "__finance__" in n]
