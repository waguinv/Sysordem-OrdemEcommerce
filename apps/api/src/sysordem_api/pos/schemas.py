"""Formatos do PDV (contrato público, ADR-0035).

O caixa guarda o troco inicial e os movimentos (venda, estorno, suprimento, sangria). A venda
rápida cria o pedido de balcão, baixa o estoque e registra as formas de pagamento no caixa
aberto. O total é sempre do backend: o frontend manda itens, desconto e o que recebeu.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from sysordem_api.catalog.schemas import Money
from sysordem_api.orders.schemas import (
    MAX_ORDER_ITEMS,
    DiscountIn,
    Notes,
    OrderItemIn,
    OrderOut,
    Reason,
)
from sysordem_api.pricing.schemas import MoneyOut

MAX_PAYMENTS = 5
MAX_INSTALLMENTS = 12

SessionStatus = Literal["aberto", "fechado"]
PosPaymentMethod = Literal["dinheiro", "pix", "cartao_debito", "cartao_credito", "outro"]
MovementKind = Literal["venda", "estorno", "suprimento", "sangria"]
ManualMovementKind = Literal["suprimento", "sangria"]
CardCode = Annotated[str, Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9-]+$")]
Note = Annotated[str, Field(max_length=200)]


def _positive(v: Decimal) -> Decimal:
    if v <= 0:
        raise ValueError("o valor precisa ser maior que zero")
    return v


# ---------- entrada ----------


class SessionOpenIn(BaseModel):
    opening_amount: Money = Field(description="Troco inicial: dinheiro na gaveta ao abrir.")


class MovementIn(BaseModel):
    kind: ManualMovementKind = Field(
        description="`suprimento`: dinheiro colocado na gaveta. `sangria`: dinheiro retirado."
    )
    amount: Money
    reason: Reason

    _p = field_validator("amount")(_positive)


class SessionCloseIn(BaseModel):
    session_id: UUID = Field(
        description="O caixa que está sendo fechado. Já fechado: devolve o mesmo (reenvio)."
    )
    counted_cash: Money = Field(description="Dinheiro contado na gaveta ao fechar.")
    note: Note | None = None


class PosPaymentIn(BaseModel):
    method: PosPaymentMethod
    amount: Money = Field(
        description=(
            "Em `dinheiro`: o valor **entregue pelo cliente** (o troco é calculado). Nas outras "
            "formas: o valor cobrado nela."
        )
    )
    installments: Annotated[int, Field(ge=1, le=MAX_INSTALLMENTS)] | None = Field(
        default=None,
        description="Só em `cartao_credito` (informativo: quem parcela é a maquininha).",
    )
    nsu: CardCode | None = Field(default=None, description="Opcional, do comprovante do cartão.")
    authorization: CardCode | None = Field(default=None, description="Opcional, do comprovante.")
    note: Note | None = Field(default=None, description='Ex.: "vale-presente" em `outro`.')

    _p = field_validator("amount")(_positive)

    @model_validator(mode="after")
    def _coerente(self) -> Self:
        if self.installments is not None and self.method != "cartao_credito":
            raise ValueError("parcelas só no cartão de crédito")
        card = self.method in ("cartao_debito", "cartao_credito")
        if not card and (self.nsu is not None or self.authorization is not None):
            raise ValueError("NSU e autorização só em cartão")
        return self


class PosSaleIn(BaseModel):
    customer_id: UUID | None = Field(default=None, description="Opcional no balcão.")
    items: list[OrderItemIn] = Field(min_length=1, max_length=MAX_ORDER_ITEMS)
    discount: DiscountIn | None = None
    notes: Notes | None = None
    payments: list[PosPaymentIn] = Field(
        max_length=MAX_PAYMENTS,
        description=(
            "Formas de pagamento (até 5; uma só de dinheiro). Vazio só quando o total é zero."
        ),
    )

    @field_validator("items")
    @classmethod
    def _sem_repetir(cls, v: list[OrderItemIn]) -> list[OrderItemIn]:
        ids = [i.variant_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("a mesma variante aparece mais de uma vez")
        return v

    @field_validator("payments")
    @classmethod
    def _um_dinheiro(cls, v: list[PosPaymentIn]) -> list[PosPaymentIn]:
        if sum(p.method == "dinheiro" for p in v) > 1:
            raise ValueError("informe o dinheiro numa linha só")
        return v


class PosCancelIn(BaseModel):
    reason: Reason


# ---------- saída ----------


class MethodTotalOut(BaseModel):
    method: PosPaymentMethod
    sales: MoneyOut = Field(description="Vendas nesta forma (em dinheiro, já sem o troco).")
    reversals: MoneyOut = Field(description="Estornos nesta forma.")
    net: MoneyOut


class SessionOut(BaseModel):
    id: UUID
    number: int = Field(description="Sequencial por empresa.")
    status: SessionStatus
    opening_amount: MoneyOut
    opened_by: UUID | None
    opened_at: datetime
    sale_count: int = Field(description="Vendas do PDV neste caixa (sem as canceladas).")
    closed_by: UUID | None
    closed_at: datetime | None
    counted_cash: MoneyOut | None = Field(description="Dinheiro contado ao fechar.")
    close_note: str | None
    # Conferência: só com `caixa.conferir` (fechamento cego para a equipe).
    expected_cash: MoneyOut | None = Field(
        description="Dinheiro esperado na gaveta. `null` sem `caixa.conferir`."
    )
    difference: MoneyOut | None = Field(
        description="Contado menos esperado (positivo = sobra). `null` se aberto ou sem conferir."
    )
    totals: list[MethodTotalOut] | None = Field(
        description="Vendas por forma de pagamento. `null` sem `caixa.conferir`."
    )
    supplies: MoneyOut | None = Field(description="Suprimentos. `null` sem `caixa.conferir`.")
    withdrawals: MoneyOut | None = Field(description="Sangrias. `null` sem `caixa.conferir`.")


class MovementOut(BaseModel):
    id: UUID
    kind: MovementKind
    method: PosPaymentMethod
    amount: MoneyOut = Field(description="Sempre positivo; o tipo diz se entra ou sai.")
    order_id: UUID | None
    order_number: int | None
    reason: str | None
    created_by: UUID | None
    created_at: datetime


class SessionDetailOut(SessionOut):
    movements: list[MovementOut]


class SessionSummary(BaseModel):
    id: UUID
    number: int
    status: SessionStatus
    opened_at: datetime
    closed_at: datetime | None
    sale_count: int
    difference: MoneyOut | None = Field(description="`null` enquanto aberto.")


class SessionPage(BaseModel):
    items: list[SessionSummary]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")


class PosPaymentOut(BaseModel):
    method: PosPaymentMethod
    amount: MoneyOut = Field(description="Valor que ficou na forma (dinheiro: já sem o troco).")
    received: MoneyOut | None = Field(description="Só em dinheiro: o valor entregue pelo cliente.")
    change: MoneyOut | None = Field(description="Só em dinheiro: o troco.")
    installments: int | None
    nsu: str | None
    authorization: str | None
    note: str | None


class PosSaleOut(BaseModel):
    """Dados do recibo não fiscal (o frontend monta com a marca da empresa)."""

    order: OrderOut
    session_id: UUID
    session_number: int
    payments: list[PosPaymentOut]
    change: MoneyOut = Field(description="Troco total entregue ao cliente.")
    cancelled: bool
