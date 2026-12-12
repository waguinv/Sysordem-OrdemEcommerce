"""Formatos de entrada e saída de preços (contrato público, ADR-0020)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, WithJsonSchema, field_validator, model_validator

from sysordem_api.catalog.schemas import MONEY_PATTERN, Money, Unit, VariantOption
from sysordem_api.stock.schemas import Quantity, QuantityOut

MAX_PRICE_ITEMS_PER_REQUEST = 500
MAX_QUOTE_ITEMS = 200

PriceListKind = Literal["atacado", "personalizada"]
PriceListStatus = Literal["ativa", "inativa"]
PriceRule = Literal["varejo", "atacado", "lista"]
ListName = Annotated[str, Field(min_length=2, max_length=60)]
MinQuantity = Annotated[
    int,
    Field(ge=1, le=10000, description="Peças somadas no pedido para liberar o atacado."),
]
# Preço de lista: maior que zero. Para tirar uma variante da lista, envie `price: null`.
ListPrice = Annotated[Money, Field(gt=0)]
MoneyOut = Annotated[Decimal, WithJsonSchema({"type": "string", "pattern": MONEY_PATTERN})]


def _strip(v: str) -> str:
    v = " ".join(v.split())
    if len(v) < 2:
        raise ValueError("use pelo menos 2 caracteres")
    return v


# ---------- listas ----------


class PriceListOut(BaseModel):
    id: UUID
    name: str
    kind: PriceListKind = Field(
        description=(
            "`atacado`: a lista única da empresa, aplicada sozinha quando o pedido soma "
            "`min_quantity` peças. `personalizada`: aplicada só quando escolhida (cliente, "
            "revendedor)."
        )
    )
    status: PriceListStatus
    min_quantity: int | None = Field(description="Só na lista `atacado`.")
    item_count: int = Field(description="Variantes com preço nesta lista.")
    created_at: datetime
    updated_at: datetime


class PriceListCreate(BaseModel):
    """Cria uma lista `personalizada`. A lista `atacado` já existe em toda empresa."""

    name: ListName

    _norm = field_validator("name")(_strip)


class PriceListUpdate(BaseModel):
    name: ListName | None = None
    status: PriceListStatus | None = None
    min_quantity: MinQuantity | None = Field(
        default=None, description="Só na lista `atacado`; nas outras, 422 `campo_so_no_atacado`."
    )

    _norm = field_validator("name")(_strip)


# ---------- preços da lista ----------


class PriceListItemOut(BaseModel):
    variant_id: UUID
    product_id: UUID
    product_code: int
    product_name: str
    sku: str
    options: list[VariantOption]
    unit: Unit
    base_price: MoneyOut = Field(description="Preço de varejo da variante (catálogo).")
    price: MoneyOut | None = Field(description="Preço nesta lista; `null` se não tem.")
    cost: MoneyOut | None = Field(description="Custo da variante; só com `custos.ver`.")


class PriceListItemPage(BaseModel):
    items: list[PriceListItemOut]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")


class PriceListItemIn(BaseModel):
    variant_id: UUID
    price: ListPrice | None = Field(description="`null` tira a variante da lista.")


class PriceListItemsSet(BaseModel):
    items: list[PriceListItemIn] = Field(min_length=1, max_length=MAX_PRICE_ITEMS_PER_REQUEST)

    @field_validator("items")
    @classmethod
    def _unicos(cls, v: list[PriceListItemIn]) -> list[PriceListItemIn]:
        ids = [i.variant_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("a mesma variante aparece mais de uma vez")
        return v


class PriceListItemsResult(BaseModel):
    updated: int = Field(description="Variantes com preço gravado ou alterado.")
    removed: int = Field(description="Variantes tiradas da lista.")


# ---------- cálculo ----------


class QuoteItemIn(BaseModel):
    variant_id: UUID
    quantity: Quantity


class QuoteIn(BaseModel):
    items: list[QuoteItemIn] = Field(min_length=1, max_length=MAX_QUOTE_ITEMS)
    price_list_id: UUID | None = Field(
        default=None,
        description=(
            "Lista `personalizada` a aplicar (ex.: a do cliente). Lista inativa ou inexistente "
            "→ 404 `lista_nao_encontrada`. Não envie junto com `customer_id`."
        ),
    )
    customer_id: UUID | None = Field(
        default=None,
        description=(
            "Cliente do pedido: aplica a lista de preço dele, se tiver uma ativa (ADR-0021). "
            "Cliente inexistente ou anonimizado → 404 `cliente_nao_encontrado`."
        ),
    )

    @model_validator(mode="after")
    def _lista_ou_cliente(self) -> Self:
        if self.price_list_id is not None and self.customer_id is not None:
            raise ValueError("envie price_list_id ou customer_id, não os dois")
        return self

    @field_validator("items")
    @classmethod
    def _unicos(cls, v: list[QuoteItemIn]) -> list[QuoteItemIn]:
        ids = [i.variant_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("a mesma variante aparece mais de uma vez")
        return v


class QuoteItemOut(BaseModel):
    variant_id: UUID
    sku: str
    quantity: QuantityOut
    base_price: MoneyOut = Field(description='Preço de varejo, para mostrar o "de/por".')
    unit_price: MoneyOut = Field(description="Preço aplicado.")
    rule: PriceRule = Field(description="De onde veio o preço aplicado.")
    price_list_id: UUID | None = Field(description="Lista usada, quando `rule` não é `varejo`.")
    total: MoneyOut = Field(description="`unit_price * quantity`, arredondado a centavos.")


class WholesaleStatus(BaseModel):
    active: bool = Field(description="A empresa tem atacado ligado (lista `atacado` ativa).")
    min_quantity: int | None
    counted: QuantityOut = Field(description="Peças do pedido que contam para o mínimo.")
    reached: bool
    missing: QuantityOut = Field(description="Peças que faltam; zero se atingiu.")


class QuoteOut(BaseModel):
    items: list[QuoteItemOut]
    subtotal: MoneyOut = Field(description="Soma dos totais com o preço aplicado.")
    base_subtotal: MoneyOut = Field(description="Soma com o preço de varejo.")
    savings: MoneyOut = Field(description="`base_subtotal - subtotal` (nunca negativo).")
    wholesale: WholesaleStatus
