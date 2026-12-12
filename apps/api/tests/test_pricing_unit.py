"""Formatos de preços (ADR-0020), sem banco."""

import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sysordem_api.pricing.schemas import (
    PriceListCreate,
    PriceListItemsSet,
    PriceListUpdate,
    QuoteIn,
)

V = str(uuid.uuid4())
W = str(uuid.uuid4())


def test_preco_da_lista_e_texto_maior_que_zero_ou_null() -> None:
    s = PriceListItemsSet.model_validate(
        {"items": [{"variant_id": V, "price": "32.90"}, {"variant_id": W, "price": None}]}
    )
    assert s.items[0].price == Decimal("32.90")
    assert s.items[1].price is None


@pytest.mark.parametrize(
    "item",
    [
        {"variant_id": V, "price": 32.9},  # número JSON
        {"variant_id": V, "price": "0"},  # zero: use null para tirar da lista
        {"variant_id": V, "price": "-1.00"},
        {"variant_id": V, "price": "1.999"},  # 3 casas
        {"variant_id": V},  # sem price: precisa dizer null explicitamente
    ],
)
def test_preco_invalido(item: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        PriceListItemsSet.model_validate({"items": [item]})


def test_lote_sem_repetir_variante_e_com_limite() -> None:
    with pytest.raises(ValidationError):
        PriceListItemsSet.model_validate(
            {"items": [{"variant_id": V, "price": "1"}, {"variant_id": V, "price": "2"}]}
        )
    with pytest.raises(ValidationError):
        PriceListItemsSet.model_validate({"items": []})
    muitos = [{"variant_id": str(uuid.uuid4()), "price": "1"} for _ in range(501)]
    with pytest.raises(ValidationError):
        PriceListItemsSet.model_validate({"items": muitos})


def test_nome_da_lista_normalizado() -> None:
    assert PriceListCreate.model_validate({"name": "  Revendedor   ouro "}).name == (
        "Revendedor ouro"
    )
    for ruim in ["", " a ", "x" * 61]:
        with pytest.raises(ValidationError):
            PriceListCreate.model_validate({"name": ruim})


def test_minimo_do_atacado() -> None:
    assert PriceListUpdate.model_validate({"min_quantity": 6}).min_quantity == 6
    for ruim in [0, -1, 10001]:
        with pytest.raises(ValidationError):
            PriceListUpdate.model_validate({"min_quantity": ruim})


def test_calculo_aceita_quantidade_texto_e_recusa_repeticao() -> None:
    q = QuoteIn.model_validate({"items": [{"variant_id": V, "quantity": "6"}]})
    assert q.items[0].quantity == Decimal("6") and q.price_list_id is None
    for corpo in [
        {"items": []},
        {"items": [{"variant_id": V, "quantity": 6}]},
        {"items": [{"variant_id": V, "quantity": "0"}]},
        {"items": [{"variant_id": V, "quantity": "1"}, {"variant_id": V, "quantity": "2"}]},
    ]:
        with pytest.raises(ValidationError):
            QuoteIn.model_validate(corpo)
