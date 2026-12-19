"""Formatos do financeiro (contrato público, ADR-0046).

Conta a pagar ou a receber com parcelas; baixa (pode ser parcial) e estorno da baixa. Nada se
apaga: cancelar a conta exige motivo e não ter baixa em vigor.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from sysordem_api.catalog.schemas import Money
from sysordem_api.pricing.schemas import MoneyOut

MAX_INSTALLMENTS = 36
MAX_TOTAL = Decimal("9999999999.99")

EntryKind = Literal["pagar", "receber"]
InstallmentStatus = Literal["aberta", "paga", "cancelada"]
InstallmentFilter = Literal["abertas", "vencidas", "pagas", "canceladas", "todas"]
PaymentKind = Literal["baixa", "estorno"]
PaymentMethod = Literal[
    "dinheiro", "pix", "cartao_debito", "cartao_credito", "boleto", "transferencia", "outro"
]


def _clean(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("não pode ficar em branco")
    return v


def _clean_optional(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


def _positive(v: Decimal) -> Decimal:
    if v <= 0:
        raise ValueError("o valor precisa ser maior que zero")
    return v


Text120 = Annotated[str, Field(min_length=1, max_length=120), AfterValidator(_clean)]
Text60 = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(_clean)]
Reason = Annotated[str, Field(min_length=3, max_length=200), AfterValidator(_clean)]
Document = Annotated[str | None, Field(max_length=40), AfterValidator(_clean_optional)]
Notes = Annotated[str | None, Field(max_length=500), AfterValidator(_clean_optional)]
Note = Annotated[str | None, Field(max_length=200), AfterValidator(_clean_optional)]
Positive = Annotated[Money, AfterValidator(_positive)]


# ---------- categorias ----------


class FinCategoryIn(BaseModel):
    kind: EntryKind
    name: Text60


class FinCategoryOut(BaseModel):
    id: UUID
    kind: EntryKind
    name: str


# ---------- contas ----------


class FinInstallmentIn(BaseModel):
    due_date: date
    amount: Positive


class FinEntryCreate(BaseModel):
    kind: EntryKind = Field(description="`pagar`: a empresa deve. `receber`: devem à empresa.")
    description: Text120 = Field(description="Ex.: Aluguel de janeiro, Fornecedor X nota 123.")
    category_id: UUID | None = Field(default=None, description="Categoria do mesmo tipo.")
    customer_id: UUID | None = Field(default=None, description="Só em conta a receber.")
    supplier_id: UUID | None = Field(default=None, description="Só em conta a pagar.")
    document: Document = Field(default=None, description="Número da nota, boleto ou recibo.")
    notes: Notes = None
    installments: list[FinInstallmentIn] = Field(
        min_length=1,
        max_length=MAX_INSTALLMENTS,
        description=(
            "Parcelas na ordem do vencimento (a 1ª vence primeiro). O valor da conta é a soma."
        ),
    )

    @model_validator(mode="after")
    def _regras(self) -> Self:
        if self.kind == "pagar" and self.customer_id is not None:
            raise ValueError("conta a pagar não tem cliente; use supplier_id")
        if self.kind == "receber" and self.supplier_id is not None:
            raise ValueError("conta a receber não tem fornecedor; use customer_id")
        dates = [i.due_date for i in self.installments]
        if dates != sorted(dates):
            raise ValueError("os vencimentos precisam estar em ordem")
        if sum((i.amount for i in self.installments), Decimal(0)) > MAX_TOTAL:
            raise ValueError("valor total acima do permitido")
        return self


class FinEntryUpdate(BaseModel):
    """Só os campos enviados mudam. Valor e parcelas não mudam (ADR-0046 §6)."""

    description: Text120 | None = None
    category_id: UUID | None = None
    customer_id: UUID | None = None
    supplier_id: UUID | None = None
    document: Document = None
    notes: Notes = None

    @field_validator("description")
    @classmethod
    def _sem_nulo(cls, v: str | None) -> str | None:
        if v is None:
            raise ValueError("a descrição não pode ficar vazia")
        return v


class FinEntryCancelIn(BaseModel):
    reason: Reason


class FinInstallmentUpdate(BaseModel):
    due_date: date = Field(description="Novo vencimento. Só para parcela aberta.")


class FinPaymentIn(BaseModel):
    amount: Positive = Field(description="Pode ser parcial; não pode passar do que falta.")
    paid_on: date = Field(description="Data em que foi pago ou recebido. Não pode ser futura.")
    method: PaymentMethod
    note: Note = None


class FinReverseIn(BaseModel):
    reason: Reason


class FinPaymentOut(BaseModel):
    id: UUID
    kind: PaymentKind
    amount: MoneyOut
    paid_on: date
    method: PaymentMethod | None
    note: str | None
    reason: str | None
    reverses_id: UUID | None = Field(description="No estorno: a baixa estornada.")
    reversed: bool = Field(description="Na baixa: se já foi estornada.")
    created_by_name: str | None
    created_at: datetime


class FinInstallmentOut(BaseModel):
    id: UUID
    entry_id: UUID
    number: int
    count: int = Field(description="Quantas parcelas a conta tem.")
    due_date: date
    amount: MoneyOut
    paid_amount: MoneyOut
    remaining: MoneyOut = Field(description="O que falta pagar (zero se paga ou cancelada).")
    status: InstallmentStatus
    overdue: bool = Field(description="Aberta com vencimento antes de hoje.")
    kind: EntryKind
    description: str
    category_name: str | None
    party_name: str | None = Field(description="Cliente ou fornecedor.")


class FinInstallmentPage(BaseModel):
    items: list[FinInstallmentOut]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")


class FinInstallmentDetailOut(FinInstallmentOut):
    payments: list[FinPaymentOut]


class FinEntryOut(BaseModel):
    id: UUID
    kind: EntryKind
    description: str
    category_id: UUID | None
    category_name: str | None
    customer_id: UUID | None
    supplier_id: UUID | None
    party_name: str | None
    document: str | None
    notes: str | None
    total: MoneyOut
    paid_amount: MoneyOut
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_by_name: str | None
    created_at: datetime
    installments: list[FinInstallmentDetailOut]


# ---------- resumo ----------


class FinKindSummary(BaseModel):
    overdue: MoneyOut = Field(description="Aberto e vencido (o que falta).")
    overdue_count: int
    due_today: MoneyOut
    next_7_days: MoneyOut = Field(description="Vence de amanhã até 7 dias.")
    next_30_days: MoneyOut = Field(description="Vence de amanhã até 30 dias.")
    settled_this_month: MoneyOut = Field(
        description="Baixas do mês corrente menos estornos (pela data do pagamento)."
    )


class FinSummaryOut(BaseModel):
    today: date
    receber: FinKindSummary
    pagar: FinKindSummary
