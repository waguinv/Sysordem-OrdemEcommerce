"""Regras puras da expedição (FUL-001, ADR-0030): qual item um código lido acerta."""

import uuid
from decimal import Decimal
from typing import Any

from sysordem_api.catalog.models import Variant
from sysordem_api.fulfillment.models import FulfillmentItem
from sysordem_api.fulfillment.service import _Line, _match, _remaining
from sysordem_api.orders.models import OrderItem


def _linha(sku: str, ean: str | None, interno: str, qtd: str, **feito: Any) -> _Line:
    item = FulfillmentItem(
        id=uuid.uuid4(),
        quantity=Decimal(qtd),
        picked=Decimal(feito.get("picked", "0")),
        checked=Decimal(feito.get("checked", "0")),
        short=Decimal(feito.get("short", "0")),
    )
    return _Line(item, OrderItem(sku=sku), Variant(sku=sku, barcode=ean, internal_code=interno))


def test_codigo_acerta_por_ean_interno_ou_sku() -> None:
    a = _linha("CAM-P", "7891234567895", "2000000000015", "2")
    b = _linha("BON-U", None, "2000000000022", "1")
    linhas = [a, b]
    assert _match(linhas, "7891234567895", True) is a
    assert _match(linhas, " 2000000000022 ", True) is b
    assert _match(linhas, "bon-u", True) is b
    assert _match(linhas, "7890000000000", True) is None
    assert _match(linhas, "", True) is None


def test_quanto_falta_em_cada_etapa() -> None:
    linha = _linha("CAM-P", None, "2000000000015", "5", picked="3", short="1", checked="2")
    assert _remaining(linha.item, True) == Decimal("1")  # separar: 5 - 3 - 1
    assert _remaining(linha.item, False) == Decimal("1")  # conferir: 3 - 2


def test_codigo_repetido_vai_para_a_linha_que_ainda_falta() -> None:
    cheia = _linha("CAM-P", "7891234567895", "2000000000015", "1", picked="1")
    outra = _linha("CAM-P2", "7891234567895", "2000000000039", "1")
    assert _match([cheia, outra], "7891234567895", True) is outra
