"""Formatos de pedidos (contrato público, ADR-0022).

Em `rascunho` (orçamento) o preço é calculado a cada leitura e nada fica reservado. Ao
**fechar**, o backend calcula o preço, copia tudo para o pedido (snapshot) e reserva o
estoque; daí em diante o pedido não muda de itens nem de valores.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from sysordem_api.catalog.schemas import Money, Unit
from sysordem_api.parties.schemas import UF, AddressIn
from sysordem_api.pricing.schemas import MoneyOut, PriceRule, WholesaleStatus
from sysordem_api.stock.schemas import Quantity, QuantityOut

MAX_ORDER_ITEMS = 200
MAX_PENDING_MINUTES = 7 * 24 * 60  # limite da reserva (ADR-0019)

OrderStatus = Literal[
    "rascunho",
    "aguardando_pagamento",
    "confirmado",
    "em_separacao",
    "embalado",
    "despachado",
    "entregue",
    "cancelado",
]
Channel = Literal["balcao", "whatsapp", "manual", "loja", "marketplace", "api"]
PanelChannel = Literal["balcao", "whatsapp", "manual"]
DeliveryMethod = Literal["retirada", "entrega"]
PaymentMethod = Literal["dinheiro", "pix", "cartao_credito", "cartao_debito", "boleto", "outro"]
# `misto`: venda do PDV paga em mais de uma forma (detalhe no caixa, ADR-0035).
PaymentMethodOut = Literal[
    "dinheiro", "pix", "cartao_credito", "cartao_debito", "boleto", "outro", "misto"
]
FulfillmentStatus = Literal["em_separacao", "embalado", "despachado", "entregue"]
Reason = Annotated[str, Field(min_length=3, max_length=200)]
Notes = Annotated[str, Field(max_length=500)]


def _percent_as_text(v: object) -> object:
    if isinstance(v, bool | int | float):
        raise ValueError('envie o percentual como texto, ex.: "10" ou "7.5"')
    return v


Percent = Annotated[
    Decimal,
    BeforeValidator(_percent_as_text),
    Field(ge=0, le=100, max_digits=5, decimal_places=2),
    WithJsonSchema(
        {"type": "string", "pattern": r"^\d{1,3}(\.\d{1,2})?$", "description": 'Ex.: "10".'}
    ),
]


PercentOut = Annotated[Decimal, WithJsonSchema({"type": "string", "description": 'Ex.: "10.00".'})]


# ---------- entrada ----------


class OrderItemIn(BaseModel):
    variant_id: UUID
    quantity: Quantity


def _unique(v: list[OrderItemIn] | None) -> list[OrderItemIn] | None:
    if v is not None:
        ids = [i.variant_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("a mesma variante aparece mais de uma vez")
    return v


DiscountValue = Annotated[
    Decimal,
    BeforeValidator(_percent_as_text),
    Field(gt=0, max_digits=12, decimal_places=2),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": r"^\d{1,10}(\.\d{1,2})?$",
            "description": 'Percentual ("10", "7.5") ou valor em reais ("15.00").',
        }
    ),
]


class DiscountIn(BaseModel):
    """Desconto no pedido todo: percentual sobre o subtotal ou valor em reais."""

    type: Literal["percent", "amount"]
    value: DiscountValue

    @model_validator(mode="after")
    def _percentual(self) -> Self:
        if self.type == "percent" and self.value > 100:
            raise ValueError("percentual até 100")
        return self


class DeliveryIn(BaseModel):
    method: DeliveryMethod = "retirada"
    address_id: UUID | None = Field(
        default=None, description="Um dos endereços do cliente do pedido."
    )
    address: AddressIn | None = Field(
        default=None, description="Endereço avulso, quando não é um dos cadastrados."
    )

    @model_validator(mode="after")
    def _endereco(self) -> Self:
        given = (self.address_id is not None) + (self.address is not None)
        if self.method == "entrega" and given != 1:
            raise ValueError("entrega precisa de address_id ou address (um dos dois)")
        if self.method == "retirada" and given:
            raise ValueError("retirada não leva endereço")
        return self


class OrderCreate(BaseModel):
    channel: PanelChannel = Field(
        default="balcao",
        description=(
            "Origem do pedido feito pelo painel. Loja e marketplace criam pedidos pelas "
            "próprias rotas."
        ),
    )
    customer_id: UUID | None = Field(default=None, description="Opcional no balcão.")
    items: list[OrderItemIn] = Field(min_length=1, max_length=MAX_ORDER_ITEMS)
    discount: DiscountIn | None = None
    shipping_amount: Money = Field(default=Decimal("0"), description="Frete combinado.")
    delivery: DeliveryIn = Field(default_factory=DeliveryIn)
    notes: Notes | None = None
    close: bool = Field(
        default=False,
        description=(
            "`false`: nasce como orçamento (`rascunho`). `true`: já fecha (preço travado, "
            "estoque reservado, `aguardando_pagamento`)."
        ),
    )

    _u = field_validator("items")(_unique)


class OrderUpdate(BaseModel):
    """Só em `rascunho`. Só os campos enviados mudam; `items` substitui a lista."""

    customer_id: UUID | None = None
    items: list[OrderItemIn] | None = Field(default=None, min_length=1, max_length=MAX_ORDER_ITEMS)
    discount: DiscountIn | None = None
    shipping_amount: Money | None = None
    delivery: DeliveryIn | None = None
    notes: Notes | None = None

    _u = field_validator("items")(_unique)

    @model_validator(mode="after")
    def _obrigatorios(self) -> Self:
        for f in ("items", "shipping_amount", "delivery"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"não pode ser nulo: {f}")
        return self


class ConfirmIn(BaseModel):
    payment_method: PaymentMethod
    note: Annotated[str, Field(max_length=200)] | None = Field(
        default=None, description='Ex.: "Pix recebido 14h, comprovante no WhatsApp".'
    )


class CancelIn(BaseModel):
    reason: Reason


class StatusIn(BaseModel):
    to: FulfillmentStatus = Field(
        description=(
            "Avanço da expedição: `confirmado → em_separacao → embalado → despachado → "
            "entregue`. Retirada pode ir direto de `confirmado` ou `embalado` para `entregue`."
        )
    )


# ---------- saída ----------


class OrderCustomerOut(BaseModel):
    id: UUID | None = Field(description="`null` se o cliente foi anonimizado ou não houve.")
    name: str
    document: str | None = Field(description="CPF mascarado sem `clientes.documento`.")
    document_masked: bool
    phone: str | None
    email: str | None


class OrderAddressOut(BaseModel):
    label: str | None
    zip_code: str
    street: str
    number: str
    complement: str | None
    district: str
    city: str
    state: UF


class OrderDeliveryOut(BaseModel):
    method: DeliveryMethod
    address: OrderAddressOut | None


class OrderItemOut(BaseModel):
    variant_id: UUID
    sku: str
    product_name: str
    options: str = Field(description='Grade em texto, ex.: "M / Azul".')
    unit: Unit
    quantity: QuantityOut
    base_price: MoneyOut = Field(description="Varejo no momento do cálculo.")
    unit_price: MoneyOut
    rule: PriceRule
    price_list_id: UUID | None
    total: MoneyOut


class OrderDiscountOut(BaseModel):
    type: Literal["percent", "amount"]
    value: MoneyOut = Field(description="Como foi informado: percentual ou reais.")
    amount: MoneyOut = Field(description="Desconto em reais aplicado ao subtotal.")


class OrderEventOut(BaseModel):
    from_status: OrderStatus | None
    to_status: OrderStatus
    at: datetime
    by: UUID | None = Field(description="Usuário; `null` quando foi o sistema (prazo vencido).")
    reason: str | None


class OrderOut(BaseModel):
    id: UUID
    number: int = Field(description="Sequencial por empresa, para falar no balcão.")
    status: OrderStatus
    channel: Channel
    prices_locked: bool = Field(
        description="`false` em rascunho: preços recalculados a cada leitura."
    )
    customer: OrderCustomerOut | None
    delivery: OrderDeliveryOut
    items: list[OrderItemOut]
    subtotal: MoneyOut
    discount: OrderDiscountOut | None
    shipping_amount: MoneyOut
    total: MoneyOut
    wholesale: WholesaleStatus | None = Field(description="Situação do atacado no cálculo.")
    payment_method: PaymentMethodOut | None
    notes: str | None
    expires_at: datetime | None = Field(
        description="Em `aguardando_pagamento`: depois disso o pedido é cancelado sozinho."
    )
    history: list[OrderEventOut]
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime


class OrderSummary(BaseModel):
    id: UUID
    number: int
    status: OrderStatus
    channel: Channel
    customer_name: str | None
    item_count: int
    total: MoneyOut | None = Field(description="`null` em rascunho (preço ainda não travado).")
    expires_at: datetime | None
    created_at: datetime


class OrderPage(BaseModel):
    items: list[OrderSummary]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")


# ---------- configuração ----------


class OrderSettingsOut(BaseModel):
    team_discount_limit: PercentOut = Field(
        description="Desconto máximo (%) que a equipe dá sem dono/administrador."
    )
    pending_minutes_online: int = Field(description="Prazo de pagamento de pedido da loja.")
    pending_minutes_manual: int = Field(
        description="Prazo de pagamento de pedido de balcão, WhatsApp ou manual."
    )


class OrderSettingsUpdate(BaseModel):
    team_discount_limit: Percent | None = None
    pending_minutes_online: Annotated[int, Field(ge=5, le=MAX_PENDING_MINUTES)] | None = None
    pending_minutes_manual: Annotated[int, Field(ge=5, le=MAX_PENDING_MINUTES)] | None = None
