"""Formatos do estoque (ADR-0019), sem banco."""

import uuid
from decimal import Decimal

import pytest
from pydantic import TypeAdapter, ValidationError

from sysordem_api.stock.schemas import CountCreate, EntryCreate, MovementCreate, OutCreate

_movimento: TypeAdapter[EntryCreate | OutCreate | CountCreate] = TypeAdapter(MovementCreate)
V = str(uuid.uuid4())


def test_tipo_escolhe_o_formato() -> None:
    e = _movimento.validate_python(
        {"type": "entrada", "items": [{"variant_id": V, "quantity": "3"}]}
    )
    assert isinstance(e, EntryCreate) and e.items[0].quantity == Decimal("3")
    c = _movimento.validate_python(
        {"type": "ajuste", "reason": "inventário", "items": [{"variant_id": V, "counted": "0"}]}
    )
    assert isinstance(c, CountCreate) and c.items[0].counted == 0


@pytest.mark.parametrize(
    "corpo",
    [
        {"type": "entrada", "items": [{"variant_id": V, "quantity": 3}]},  # número JSON
        {"type": "entrada", "items": [{"variant_id": V, "quantity": "0"}]},  # zero
        {"type": "entrada", "items": [{"variant_id": V, "quantity": "-1"}]},
        {"type": "entrada", "items": [{"variant_id": V, "quantity": "1.2345"}]},  # 4 casas
        {"type": "entrada", "items": []},
        {"type": "saida", "items": [{"variant_id": V, "quantity": "1"}]},  # sem motivo
        {"type": "ajuste", "reason": "inventário", "items": [{"variant_id": V, "counted": "-1"}]},
        {"type": "estorno", "reason": "xxx", "items": [{"variant_id": V, "quantity": "1"}]},
        {
            "type": "entrada",
            "items": [{"variant_id": V, "quantity": "1"}, {"variant_id": V, "quantity": "2"}],
        },
    ],
)
def test_movimento_invalido(corpo: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _movimento.validate_python(corpo)


def test_custo_da_entrada_e_dinheiro() -> None:
    e = _movimento.validate_python(
        {"type": "entrada", "items": [{"variant_id": V, "quantity": "2", "unit_cost": "12.50"}]}
    )
    assert isinstance(e, EntryCreate) and e.items[0].unit_cost == Decimal("12.50")
    with pytest.raises(ValidationError):
        _movimento.validate_python(
            {"type": "entrada", "items": [{"variant_id": V, "quantity": "2", "unit_cost": 12.5}]}
        )
