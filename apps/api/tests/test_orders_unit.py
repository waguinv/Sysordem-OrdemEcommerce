"""Formatos e estados do pedido (ADR-0022), sem banco."""

import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sysordem_api.orders.schemas import (
    DeliveryIn,
    DiscountIn,
    OrderCreate,
    OrderSettingsUpdate,
    OrderUpdate,
)
from sysordem_api.orders.states import can_advance, can_cancel

V = str(uuid.uuid4())
ITEM = {"variant_id": V, "quantity": "2"}
ENDERECO = {
    "zip_code": "01310-100",
    "street": "Av. Paulista",
    "number": "1000",
    "district": "Bela Vista",
    "city": "São Paulo",
    "state": "SP",
}


# ---------- estados ----------


@pytest.mark.parametrize(
    ("de", "para", "entrega", "ok"),
    [
        ("confirmado", "em_separacao", "entrega", True),
        ("em_separacao", "embalado", "entrega", True),
        ("embalado", "despachado", "entrega", True),
        ("despachado", "entregue", "entrega", True),
        ("confirmado", "entregue", "retirada", True),  # balcão
        ("embalado", "entregue", "retirada", True),
        ("confirmado", "entregue", "entrega", False),  # entrega não pula o despacho
        ("embalado", "entregue", "entrega", False),
        ("em_separacao", "confirmado", "entrega", False),  # nunca para trás
        ("aguardando_pagamento", "em_separacao", "entrega", False),  # sem pagamento
        ("rascunho", "entregue", "retirada", False),
        ("entregue", "despachado", "entrega", False),
        ("cancelado", "em_separacao", "entrega", False),
    ],
)
def test_avanco_da_expedicao(de: str, para: str, entrega: str, ok: bool) -> None:
    assert can_advance(de, para, entrega) is ok


@pytest.mark.parametrize(
    ("estado", "ok"),
    [
        ("rascunho", True),
        ("aguardando_pagamento", True),
        ("confirmado", True),
        ("em_separacao", True),
        ("embalado", True),
        ("despachado", False),
        ("entregue", False),
        ("cancelado", False),
    ],
)
def test_o_que_pode_cancelar(estado: str, ok: bool) -> None:
    assert can_cancel(estado) is ok


# ---------- formatos ----------


def test_pedido_minimo_nasce_orcamento_de_balcao_com_retirada() -> None:
    o = OrderCreate.model_validate({"items": [ITEM]})
    assert (o.channel, o.close, o.delivery.method, o.shipping_amount) == (
        "balcao",
        False,
        "retirada",
        Decimal("0"),
    )


@pytest.mark.parametrize(
    "corpo",
    [
        {"items": []},
        {"items": [ITEM, ITEM]},
        {"items": [ITEM], "channel": "loja"},  # loja cria pela rota pública
        {"items": [ITEM], "shipping_amount": 10},  # número JSON
        {"items": [ITEM], "delivery": {"method": "entrega"}},  # sem endereço
        {"items": [ITEM], "delivery": {"method": "retirada", "address": ENDERECO}},
        {
            "items": [ITEM],
            "delivery": {"method": "entrega", "address": ENDERECO, "address_id": V},
        },
    ],
)
def test_pedido_invalido(corpo: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        OrderCreate.model_validate(corpo)


def test_entrega_com_endereco_do_cliente_ou_avulso() -> None:
    assert DeliveryIn.model_validate({"method": "entrega", "address_id": V}).address_id
    d = DeliveryIn.model_validate({"method": "entrega", "address": ENDERECO})
    assert d.address is not None and d.address.zip_code == "01310100"


@pytest.mark.parametrize(
    ("corpo", "ok"),
    [
        ({"type": "percent", "value": "10"}, True),
        ({"type": "percent", "value": "7.5"}, True),
        ({"type": "amount", "value": "15.00"}, True),
        ({"type": "amount", "value": "250"}, True),  # valor acima de 100 só em reais
        ({"type": "percent", "value": "100.01"}, False),
        ({"type": "percent", "value": "0"}, False),
        ({"type": "amount", "value": "-1"}, False),
        ({"type": "amount", "value": "1.999"}, False),
        ({"type": "amount", "value": 10}, False),  # número JSON
    ],
)
def test_desconto(corpo: dict[str, object], ok: bool) -> None:
    if ok:
        DiscountIn.model_validate(corpo)
    else:
        with pytest.raises(ValidationError):
            DiscountIn.model_validate(corpo)


def test_alteracao_de_orcamento() -> None:
    u = OrderUpdate.model_validate({"customer_id": None, "discount": None})
    assert u.model_fields_set == {"customer_id", "discount"}
    for campo in ("items", "shipping_amount", "delivery"):
        with pytest.raises(ValidationError):
            OrderUpdate.model_validate({campo: None})


def test_configuracao_respeita_o_limite_da_reserva() -> None:
    OrderSettingsUpdate.model_validate(
        {"pending_minutes_manual": 10080, "team_discount_limit": "15"}
    )
    for corpo in (
        {"pending_minutes_manual": 10081},  # mais de 7 dias
        {"pending_minutes_online": 4},
        {"team_discount_limit": "101"},
    ):
        with pytest.raises(ValidationError):
            OrderSettingsUpdate.model_validate(corpo)
