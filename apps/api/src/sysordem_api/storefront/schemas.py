"""Formatos da loja pública (WEB-001 e WEB-002, ADR-0044 e ADR-0045).

Nada aqui pode trazer custo, SKU, código de barras, estoque exato ou dado de outro cliente: a
loja é lida por qualquer pessoa, sem login.
"""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from sysordem_api.brand.schemas import BrandTokens
from sysordem_api.catalog.schemas import Money, Unit
from sysordem_api.orders.schemas import OrderStatus
from sysordem_api.parties.documents import (
    cpf_valido,
    normalize_document,
    normalize_phone,
    normalize_zip,
)
from sysordem_api.parties.schemas import UF

MAX_CART_ITEMS = 50
MAX_CART_QUANTITY = 99
CartLineStatus = Literal["ok", "ajustado", "indisponivel"]


class StoreCategory(BaseModel):
    id: UUID
    name: str


class StoreCheckout(BaseModel):
    pix: bool = Field(description="A loja recebe Pix online (conta do Mercado Pago conectada).")
    sandbox: bool = Field(description="Pix de teste (conta do provedor em modo sandbox).")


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
    whatsapp: str | None = Field(
        description="WhatsApp da loja (só dígitos, com DDD), para o cliente combinar o pedido."
    )
    checkout: StoreCheckout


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


class _CartItems(BaseModel):
    items: list[CartItemIn] = Field(min_length=1, max_length=MAX_CART_ITEMS)

    @model_validator(mode="after")
    def _sem_repetir(self) -> Self:
        ids = [i.variant_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("cada variante aparece uma vez só na sacola")
        return self


# ---------- entrega (WEB-002, ADR-0045) ----------


def _zip(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    z = normalize_zip(v)
    if z is None:
        raise ValueError("CEP com 8 dígitos")
    return z


def _text(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


StoreDeliveryKind = Literal["retirada", "entrega_propria", "transportadora"]


class StoreDeliveryIn(_CartItems):
    zip_code: Annotated[str, Field(max_length=10)] | None = Field(
        default=None, description="CEP de destino, com ou sem hífen. Sem ele, só a retirada."
    )

    _z = field_validator("zip_code")(_zip)


class StoreDeliveryOption(BaseModel):
    id: str = Field(
        description="`retirada`, `zona:<uuid>` ou `<provedor>:<serviço>`; vai no pedido.",
        examples=["retirada"],
    )
    kind: StoreDeliveryKind
    label: str = Field(description='Ex.: "Retirar na loja", "Centro", "PAC".')
    company: str | None
    price: Money = Field(description="Preço final (0 quando grátis).")
    original_price: Money | None = Field(description="Antes do frete grátis, quando houve.")
    free: bool
    days_min: int | None
    days_max: int | None
    instructions: str | None = Field(description="Instruções da retirada.")


class StoreDeliveryOut(BaseModel):
    zip_code: str | None
    subtotal: Money = Field(description="Subtotal da sacola conferida no servidor.")
    options: list[StoreDeliveryOption] = Field(
        description="Retirada primeiro; depois do mais barato. Vazia: a loja não entrega aí."
    )


# ---------- pedido (WEB-002, ADR-0045) ----------

StorePayment = Literal["pix", "combinar"]


class StoreCustomerIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    whatsapp: Annotated[str, Field(max_length=20, description="Com DDD; sai só com dígitos.")]
    email: Annotated[EmailStr, Field(max_length=320)] | None = Field(
        default=None, description="Opcional; obrigatório para pagar com Pix online."
    )
    cpf: Annotated[str, Field(max_length=14)] | None = Field(
        default=None, description="Opcional; com ou sem pontuação."
    )

    _n = field_validator("name")(_text)

    @field_validator("whatsapp")
    @classmethod
    def _fone(cls, v: str) -> str:
        phone = normalize_phone(v)
        if phone is None:
            raise ValueError("WhatsApp com DDD: 10 ou 11 dígitos")
        return phone

    @field_validator("cpf")
    @classmethod
    def _cpf(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        doc = normalize_document(v)
        if not cpf_valido(doc):
            raise ValueError("CPF inválido")
        return doc


class StoreAddressIn(BaseModel):
    zip_code: Annotated[str, Field(max_length=10, description="CEP, com ou sem hífen.")]
    street: Annotated[str, Field(min_length=2, max_length=120)]
    number: Annotated[
        str, Field(min_length=1, max_length=10, description='Use "S/N" se não houver.')
    ]
    complement: Annotated[str, Field(max_length=60)] | None = None
    district: Annotated[str, Field(min_length=2, max_length=60)]
    city: Annotated[str, Field(min_length=2, max_length=60)]
    state: UF

    _t = field_validator("street", "number", "complement", "district", "city")(_text)

    @field_validator("zip_code")
    @classmethod
    def _cep(cls, v: str) -> str:
        z = _zip(v)
        if z is None:
            raise ValueError("CEP com 8 dígitos")
        return z


class StoreDeliveryChoice(BaseModel):
    option_id: Annotated[str, Field(min_length=1, max_length=80)] = Field(
        description="Uma das opções de `POST /delivery-options`; o preço é recalculado aqui."
    )
    address: StoreAddressIn | None = Field(
        default=None, description="Obrigatório em toda opção que não seja `retirada`."
    )

    @model_validator(mode="after")
    def _endereco(self) -> Self:
        if (self.option_id == "retirada") == (self.address is not None):
            raise ValueError("entrega precisa de endereço; retirada não leva endereço")
        return self


class StoreOrderIn(_CartItems):
    customer: StoreCustomerIn
    delivery: StoreDeliveryChoice
    payment: StorePayment = Field(
        description="`pix`: Pix online (só se a loja recebe). `combinar`: pelo WhatsApp da loja."
    )
    notes: Annotated[str, Field(max_length=500)] | None = Field(
        default=None, description="Observação do cliente para a loja."
    )
    expected_total: Money = Field(
        description=(
            "Total que a pessoa viu (produtos + frete). Diferente do calculado no servidor: "
            "409 `total_mudou`, nada é criado."
        )
    )

    _o = field_validator("notes")(_text)

    @model_validator(mode="after")
    def _pix_pede_email(self) -> Self:
        if self.payment == "pix" and self.customer.email is None:
            raise ValueError("o Pix online pede e-mail (exigência do Mercado Pago)")
        return self


class StoreOrderLine(BaseModel):
    product_name: str
    options: list[CartLineOption]
    quantity: int
    unit_price: Money
    total: Money


class StoreOrderAddress(BaseModel):
    zip_code: str
    street: str
    number: str
    complement: str | None
    district: str
    city: str
    state: str


class StoreOrderDelivery(BaseModel):
    method: Literal["retirada", "entrega"]
    label: str | None = Field(description='Opção escolhida, ex.: "Retirar na loja", "PAC".')
    address: StoreOrderAddress | None


class StoreOrderCustomer(BaseModel):
    name: str
    whatsapp: str
    email: str | None


class StoreOrderOut(BaseModel):
    number: int = Field(description="Número do pedido na loja.")
    status: OrderStatus
    created_at: datetime
    expires_at: datetime | None = Field(
        description="Até quando o pedido espera o pagamento; depois, é cancelado sozinho."
    )
    items: list[StoreOrderLine]
    subtotal: Money
    shipping_amount: Money
    total: Money
    delivery: StoreOrderDelivery
    customer: StoreOrderCustomer = Field(description="Só o que a própria pessoa digitou.")
    notes: str | None
    pix_available: bool = Field(
        description="Dá para pagar com Pix online agora (aguardando pagamento e loja recebe Pix)."
    )
    whatsapp: str | None = Field(description="WhatsApp da loja, para combinar o pagamento.")


class StoreOrderCreated(StoreOrderOut):
    token: str = Field(
        description=(
            "Código secreto do pedido: a página dele é `/{slug}/pedido/{token}`. Aparece só "
            "aqui; o servidor guarda apenas o hash."
        )
    )


class StorePixOut(BaseModel):
    qr_code: str = Field(description="Pix copia e cola.")
    qr_code_base64: str | None = Field(description="Imagem PNG do QR em base64.")
    ticket_url: str | None
    amount: Money
    expires_at: datetime | None
    sandbox: bool = Field(description="Pix de teste: não cobra de verdade.")
