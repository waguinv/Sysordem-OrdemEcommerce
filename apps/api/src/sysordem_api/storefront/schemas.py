"""Formatos da loja pública (WEB-001, ADR-0044).

Nada aqui pode trazer custo, SKU, código de barras, estoque exato ou dado de cliente: a loja é
lida por qualquer pessoa, sem login.
"""

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from sysordem_api.brand.schemas import BrandTokens
from sysordem_api.catalog.schemas import Money, Unit

MAX_CART_ITEMS = 50
MAX_CART_QUANTITY = 99
CartLineStatus = Literal["ok", "ajustado", "indisponivel"]


class StoreCategory(BaseModel):
    id: UUID
    name: str


class StoreOut(BaseModel):
    slug: str
    name: str
    brand: BrandTokens = Field(
        description=(
            "Marca publicada (ou o tema padrão). As imagens apontam para "
            "`/api/v1/storefront/{slug}/assets/{id}`."
        )
    )
    categories: list[StoreCategory] = Field(
        description="Só as categorias com ao menos um produto à venda, em ordem alfabética."
    )


class StoreSwatch(BaseModel):
    value: str
    swatch: str | None = Field(description="Cor em hexadecimal (#rrggbb), quando houver.")


class StoreProductCard(BaseModel):
    code: int = Field(description="Código curto do produto; é o endereço da página dele.")
    name: str
    category_id: UUID | None
    price_from: Money = Field(description="Menor preço entre as variantes à venda.")
    price_to: Money = Field(description="Maior preço; igual a `price_from` quando é um só.")
    available: bool = Field(description="Há ao menos uma variante com estoque.")
    swatches: list[StoreSwatch] = Field(
        description="Cores da grade (até 8), para mostrar na vitrine. Vazio sem cor."
    )


class StoreProductPage(BaseModel):
    items: list[StoreProductCard]
    next_cursor: str | None


class StoreOptionValue(BaseModel):
    value_id: UUID
    value: str
    swatch: str | None


class StoreOptionGroup(BaseModel):
    attribute_id: UUID
    attribute: str = Field(description='Nome do atributo, ex.: "Cor", "Tamanho".')
    values: list[StoreOptionValue] = Field(description="Na ordem da grade (P, M, G…).")


class StoreVariantOption(BaseModel):
    attribute_id: UUID
    value_id: UUID


class StoreVariant(BaseModel):
    id: UUID
    options: list[StoreVariantOption]
    price: Money
    available: bool


class StoreProduct(BaseModel):
    code: int
    name: str
    description: str | None
    category_id: UUID | None
    category_name: str | None
    unit: Unit
    price_from: Money
    price_to: Money
    available: bool
    options: list[StoreOptionGroup] = Field(description="Vazio para produto sem grade.")
    variants: list[StoreVariant] = Field(description="Só as variantes ativas, na ordem da grade.")


class CartItemIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(ge=1, le=MAX_CART_QUANTITY)


class CartQuoteIn(BaseModel):
    items: list[CartItemIn] = Field(min_length=1, max_length=MAX_CART_ITEMS)

    @model_validator(mode="after")
    def _sem_repetir(self) -> Self:
        ids = [i.variant_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("cada variante aparece uma vez só na sacola")
        return self


class CartLineOption(BaseModel):
    attribute: str
    value: str


class CartLineOut(BaseModel):
    variant_id: UUID
    status: CartLineStatus = Field(
        description=(
            "`ok`; `ajustado` (quantidade reduzida ao disponível, veja `max_quantity`); "
            "`indisponivel` (inativa, esgotada ou inexistente: mesma resposta)."
        )
    )
    product_code: int | None = Field(description="`null` quando indisponível.")
    product_name: str | None
    options: list[CartLineOption]
    quantity: int = Field(description="Quantidade conferida (0 quando indisponível).")
    max_quantity: int | None = Field(description="Só quando `ajustado`: o máximo disponível.")
    unit_price: Money | None
    line_total: Money
    wholesale: bool = Field(description="O preço de atacado foi aplicado nesta linha.")


class CartQuoteOut(BaseModel):
    items: list[CartLineOut] = Field(description="Na mesma ordem da sacola enviada.")
    subtotal: Money = Field(description="Soma das linhas; frete e descontos vêm no checkout.")
    item_count: int = Field(description="Total de peças conferidas.")
    changed: bool = Field(description="Algum item foi ajustado ou ficou indisponível.")
