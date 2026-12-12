"""Formatos de entrada e saída do estoque (contrato público, ADR-0019)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, Field, WithJsonSchema, field_validator

from sysordem_api.catalog.schemas import Money, Unit, VariantOption

QUANTITY_PATTERN = r"^\d{1,9}(\.\d{1,3})?$"
SIGNED_QUANTITY_PATTERN = r"^-?\d{1,9}(\.\d{1,3})?$"
MAX_ITEMS_PER_MOVEMENT = 200

# Unidades contadas em peças: quantidade fracionada é recusada (`quantidade_fracionada`).
DISCRETE_UNITS: frozenset[str] = frozenset({"un", "par", "cx", "pct"})


def _quantity_as_text(v: object) -> object:
    """Como o dinheiro: quantidade chega como texto ("2" ou "0.750"), nunca número JSON."""
    if isinstance(v, bool | int | float):
        raise ValueError('envie a quantidade como texto, ex.: "2" ou "0.750"')
    return v


# Quantidade: decimal com até 3 casas (kg, m, l), nunca float. No JSON, string.
Quantity = Annotated[
    Decimal,
    BeforeValidator(_quantity_as_text),
    Field(max_digits=12, decimal_places=3, gt=0),
    WithJsonSchema(
        {"type": "string", "pattern": QUANTITY_PATTERN, "description": 'Maior que zero, ex.: "2".'}
    ),
]
CountedQuantity = Annotated[
    Decimal,
    BeforeValidator(_quantity_as_text),
    Field(max_digits=12, decimal_places=3, ge=0),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": QUANTITY_PATTERN,
            "description": 'Quantidade contada na prateleira, ex.: "7" (zero vale).',
        }
    ),
]
# Saída: saldo e disponível nunca negativos; o delta do movimento tem sinal.
QuantityOut = Annotated[Decimal, WithJsonSchema({"type": "string", "pattern": QUANTITY_PATTERN})]
SignedQuantityOut = Annotated[
    Decimal,
    WithJsonSchema(
        {
            "type": "string",
            "pattern": SIGNED_QUANTITY_PATTERN,
            "description": 'Com sinal: entrada positiva, saída negativa, ex.: "-2".',
        }
    ),
]

Reason = Annotated[str, Field(min_length=3, max_length=200)]
MovementType = Literal["entrada", "saida", "ajuste", "estorno", "venda"]


class WarehouseOut(BaseModel):
    id: UUID
    name: str
    is_default: bool = Field(description="Depósito usado quando `warehouse_id` não é enviado.")


# ---------- saldo ----------


class BalanceOut(BaseModel):
    variant_id: UUID
    product_id: UUID
    product_code: int
    product_name: str
    sku: str
    options: list[VariantOption]
    unit: Unit
    warehouse_id: UUID
    on_hand: QuantityOut = Field(description="Físico: o que está na prateleira.")
    reserved: QuantityOut = Field(description="Reservas válidas (não vencidas).")
    available: QuantityOut = Field(description="Físico menos reservado; o que pode ser vendido.")


class BalancePage(BaseModel):
    items: list[BalanceOut]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")


# ---------- movimentos ----------


def _unique_variants(items: list[BaseModel]) -> list[BaseModel]:
    ids = [i.variant_id for i in items]  # type: ignore[attr-defined]
    if len(ids) != len(set(ids)):
        raise ValueError("a mesma variante aparece mais de uma vez")
    return items


class EntryItemIn(BaseModel):
    variant_id: UUID
    quantity: Quantity
    unit_cost: Money | None = Field(
        default=None, description="Custo unitário desta entrada. Exige `custos.ver`."
    )


class OutItemIn(BaseModel):
    variant_id: UUID
    quantity: Quantity


class CountItemIn(BaseModel):
    variant_id: UUID
    counted: CountedQuantity


class EntryCreate(BaseModel):
    """Entrada de mercadoria (recebimento). Exige `estoque.entrada`."""

    type: Literal["entrada"]
    warehouse_id: UUID | None = None
    reason: Annotated[str, Field(max_length=200)] | None = None
    items: list[EntryItemIn] = Field(min_length=1, max_length=MAX_ITEMS_PER_MOVEMENT)

    _unicos = field_validator("items")(_unique_variants)


class OutCreate(BaseModel):
    """Saída manual (perda, avaria, uso interno). Exige `estoque.ajustar` e motivo."""

    type: Literal["saida"]
    warehouse_id: UUID | None = None
    reason: Reason
    items: list[OutItemIn] = Field(min_length=1, max_length=MAX_ITEMS_PER_MOVEMENT)

    _unicos = field_validator("items")(_unique_variants)


class CountCreate(BaseModel):
    """Ajuste por contagem (inventário): informa o que foi contado; o backend calcula a diferença.

    Exige `estoque.ajustar` e motivo.
    """

    type: Literal["ajuste"]
    warehouse_id: UUID | None = None
    reason: Reason
    items: list[CountItemIn] = Field(min_length=1, max_length=MAX_ITEMS_PER_MOVEMENT)

    _unicos = field_validator("items")(_unique_variants)


MovementCreate = Annotated[EntryCreate | OutCreate | CountCreate, Field(discriminator="type")]


class ReverseIn(BaseModel):
    reason: Reason


class MovementItemOut(BaseModel):
    variant_id: UUID
    sku: str
    product_name: str
    quantity: SignedQuantityOut
    unit_cost: Money | None = Field(description="`null` sem `custos.ver` ou quando não informado.")
    on_hand_after: QuantityOut = Field(description="Físico da variante logo após este movimento.")


class MovementOut(BaseModel):
    id: UUID
    type: MovementType
    warehouse: WarehouseOut
    reason: str | None
    source_type: str | None = Field(description="Origem automática, ex.: `pedido`. Manual: null.")
    source_id: UUID | None
    reverses_id: UUID | None = Field(description="Em um estorno: o movimento estornado.")
    reversed_by_id: UUID | None = Field(description="Se este movimento já foi estornado.")
    created_by: UUID | None = Field(description="Usuário; null quando foi o sistema.")
    created_at: datetime
    items: list[MovementItemOut]


class MovementSummary(BaseModel):
    id: UUID
    type: MovementType
    warehouse_id: UUID
    reason: str | None
    reverses_id: UUID | None
    reversed_by_id: UUID | None
    created_by: UUID | None
    created_at: datetime
    item_count: int


class MovementPage(BaseModel):
    items: list[MovementSummary]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")
