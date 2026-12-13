"""Texto, link wa.me e validação do número (MSG-001). Sem banco."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import unquote

import pytest
from pydantic import ValidationError

from sysordem_api.messaging.provider import WaMeLink, provider_for
from sysordem_api.messaging.schemas import MessagingSettingsUpdate
from sysordem_api.messaging.templates import MAX_ITEMS, brl, order_message, quantity
from sysordem_api.orders.schemas import OrderOut


def _item(nome: str, opcoes: str, unit: str, q: str, total: str) -> dict[str, Any]:
    return {
        "variant_id": uuid.uuid4(),
        "sku": "X",
        "product_name": nome,
        "options": opcoes,
        "unit": unit,
        "quantity": Decimal(q),
        "base_price": Decimal(total),
        "unit_price": Decimal(total),
        "rule": "varejo",
        "price_list_id": None,
        "total": Decimal(total),
    }


def _pedido(**kw: Any) -> OrderOut:
    agora = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
    base: dict[str, Any] = {
        "id": uuid.uuid4(),
        "number": 12,
        "status": "aguardando_pagamento",
        "channel": "whatsapp",
        "prices_locked": True,
        "customer": {
            "id": uuid.uuid4(),
            "name": "Maria Lima",
            "document": None,
            "document_masked": False,
            "phone": "11987654321",
            "email": None,
        },
        "delivery": {"method": "retirada", "address": None},
        "items": [
            _item("Camiseta", "M / Azul", "un", "2", "100.00"),
            _item("Tecido", "", "kg", "1.500", "1234.50"),
        ],
        "subtotal": Decimal("1334.50"),
        "discount": None,
        "shipping_amount": Decimal("0"),
        "total": Decimal("1334.50"),
        "wholesale": None,
        "payment_method": None,
        "notes": None,
        "expires_at": agora,
        "history": [],
        "created_by": None,
        "created_at": agora,
        "updated_at": agora,
    }
    return OrderOut.model_validate(base | kw)


def test_formatos_brasileiros() -> None:
    assert brl(Decimal("1234.5")) == "R$ 1.234,50"
    assert brl(Decimal("0")) == "R$ 0,00"
    assert quantity(Decimal("2.000")) == "2"
    assert quantity(Decimal("1.500")) == "1,5"
    assert quantity(Decimal("10")) == "10"


def test_mensagem_do_pedido_aguardando_pagamento() -> None:
    texto = order_message(_pedido(), "Ateliê A")
    assert texto == (
        "Olá, Maria! Aqui é da Ateliê A.\n"
        "\n"
        "Pedido nº 12\n"
        "• 2x Camiseta (M / Azul): R$ 100,00\n"
        "• 1,5 kg Tecido: R$ 1.234,50\n"
        "\n"
        "Total: R$ 1.334,50\n"
        "\n"
        "Aguardando pagamento até 13/12 às 12:00."
    )


def test_mensagem_mostra_desconto_frete_e_situacao() -> None:
    p = _pedido(
        status="embalado",
        delivery={"method": "entrega", "address": None},
        discount={"type": "amount", "value": Decimal("10"), "amount": Decimal("10")},
        shipping_amount=Decimal("15"),
        expires_at=None,
    )
    texto = order_message(p, "Loja")
    assert "Desconto: -R$ 10,00\nFrete: R$ 15,00\nTotal:" in texto
    assert texto.endswith("Seu pedido está embalado e sai em breve.")
    retirada = order_message(_pedido(status="embalado", expires_at=None), "Loja")
    assert retirada.endswith("Seu pedido está pronto para retirada.")


@pytest.mark.parametrize(
    ("status", "fim"),
    [
        ("rascunho", "os preços podem mudar até o pedido ser fechado."),
        ("confirmado", "Pagamento confirmado! Já vamos separar seu pedido."),
        ("em_separacao", "Estamos separando seu pedido."),
        ("despachado", "Seu pedido saiu para entrega."),
        ("entregue", "Pedido entregue. Obrigado pela compra!"),
        ("cancelado", "Este pedido foi cancelado."),
    ],
)
def test_cada_situacao_tem_seu_texto(status: str, fim: str) -> None:
    assert order_message(_pedido(status=status), "Loja").endswith(fim)


def test_orcamento_e_lista_longa() -> None:
    itens = [_item(f"Peça {n}", "", "un", "1", "1.00") for n in range(MAX_ITEMS + 2)]
    texto = order_message(_pedido(status="rascunho", items=itens), "Loja")
    assert "Orçamento nº 12" in texto
    assert f"Peça {MAX_ITEMS - 1}" in texto and f"Peça {MAX_ITEMS}:" not in texto
    assert "• e mais 2 itens" in texto


def test_sem_nome_do_cliente() -> None:
    assert order_message(_pedido(customer=None), "Loja").startswith("Olá! Aqui é da Loja.")


def test_link_wa_me_com_texto_codificado() -> None:
    msg = WaMeLink().compose("11987654321", "Olá, Maria!\nTotal: R$ 10,00 & mais")
    assert msg.to == "5511987654321"
    assert msg.mode == "link"
    prefixo = "https://wa.me/5511987654321?text="
    assert msg.url.startswith(prefixo)
    codificado = msg.url.removeprefix(prefixo)
    assert " " not in codificado and "&" not in codificado and "\n" not in codificado
    assert unquote(codificado) == msg.text


def test_modo_desconhecido_falha() -> None:
    assert isinstance(provider_for("link"), WaMeLink)
    with pytest.raises(ValueError, match="desconhecido"):
        provider_for("api_oficial")


def test_numero_da_loja_normalizado() -> None:
    assert MessagingSettingsUpdate(whatsapp_number="+55 (11) 98765-4321").whatsapp_number == (
        "11987654321"
    )
    assert MessagingSettingsUpdate(whatsapp_number="  ").whatsapp_number is None
    assert MessagingSettingsUpdate(whatsapp_number=None).whatsapp_number is None
    assert "whatsapp_number" not in MessagingSettingsUpdate().model_fields_set
    with pytest.raises(ValidationError):
        MessagingSettingsUpdate(whatsapp_number="98765-4321")
