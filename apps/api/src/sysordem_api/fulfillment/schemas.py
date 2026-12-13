"""Formatos da expedição (FUL-001 parte A, ADR-0030).

Uma tarefa por pedido confirmado. Separar e conferir por leitura do código (EAN, código interno
ou SKU); faltas esperam a decisão do gestor; volumes fechados levam o pedido para `embalado`.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from sysordem_api.stock.schemas import Quantity, QuantityOut

TaskStatus = Literal[
    "a_separar", "separando", "com_falta", "a_conferir", "conferindo", "embalado", "cancelado"
]
Stage = Literal["separar", "conferir", "decidir"]
ShortageReason = Literal["sem_saldo", "avariado", "nao_encontrado"]
Decision = Literal["aguardar_reposicao", "cancelar_pedido"]
Reason = Annotated[str, Field(min_length=3, max_length=200)]


# ---------- configuração ----------


class FulfillmentSettingsOut(BaseModel):
    scan_required: bool = Field(
        description=(
            "Leitura obrigatória (padrão). `false`: a tela pode confirmar o item sem ler o código "
            "(fica marcado como confirmação manual)."
        )
    )


class FulfillmentSettingsUpdate(BaseModel):
    scan_required: bool


# ---------- fila ----------


class TaskSummary(BaseModel):
    id: UUID
    order_id: UUID
    order_number: int
    status: TaskStatus
    delivery_method: str = Field(description="`retirada` vem primeiro na fila.")
    customer_name: str | None
    items_count: int = Field(description="Peças no pedido (soma das quantidades, arredondada).")
    picker_id: UUID | None = Field(description="Quem está separando (ou separou).")
    packer_id: UUID | None = Field(description="Quem está conferindo (ou conferiu).")
    confirmed_at: datetime


# ---------- tarefa ----------


class TaskItemOut(BaseModel):
    id: UUID
    variant_id: UUID
    sku: str | None
    product_name: str | None
    options: str | None = Field(description='Grade, ex.: "M / Azul".')
    barcode: str | None
    internal_code: str
    quantity: QuantityOut
    picked: QuantityOut = Field(description="Separado.")
    checked: QuantityOut = Field(description="Conferido.")
    short: QuantityOut = Field(description="Falta registrada e ainda não decidida.")


class ShortageOut(BaseModel):
    id: UUID
    item_id: UUID
    quantity: QuantityOut
    reason: ShortageReason
    note: str | None
    status: Literal["aberta", "aguardando_reposicao", "baixada"] = Field(
        description=(
            "`aberta`: espera a decisão. `aguardando_reposicao`: o gestor mandou esperar. "
            "`baixada`: o pedido foi cancelado e o estoque recebeu a saída."
        )
    )
    created_by: UUID | None
    created_at: datetime
    decided_by: UUID | None
    decided_at: datetime | None


class PackageOut(BaseModel):
    number: int = Field(description="Volume 1, 2... de `total`.")
    total: int
    weight_grams: int | None
    height_cm: int | None
    width_cm: int | None
    length_cm: int | None


class TaskOut(TaskSummary):
    items: list[TaskItemOut]
    shortages: list[ShortageOut]
    packages: list[PackageOut]
    wrong_scans: int = Field(description="Leituras de código que não era da tarefa.")
    picked_at: datetime | None
    packed_at: datetime | None


# ---------- ações ----------


class StartIn(BaseModel):
    take_over: bool = Field(
        default=False,
        description="Assumir a tarefa que está com outra pessoa (fica na auditoria).",
    )


class ScanIn(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=40)] = Field(
        description="Código lido: EAN, código interno ou SKU."
    )
    quantity: Quantity = Field(default=Decimal(1), description="Peças desta leitura (padrão 1).")


class ConfirmItemIn(BaseModel):
    quantity: Quantity


class ShortageIn(BaseModel):
    item_id: UUID
    quantity: Quantity
    reason: ShortageReason
    note: Annotated[str, Field(max_length=200)] | None = None


class DecisionIn(BaseModel):
    decision: Decision
    reason: Reason


class ReturnIn(BaseModel):
    reason: Reason


class PackageIn(BaseModel):
    weight_grams: Annotated[int, Field(ge=1, le=1_000_000)] | None = None
    height_cm: Annotated[int, Field(ge=1, le=500)] | None = None
    width_cm: Annotated[int, Field(ge=1, le=500)] | None = None
    length_cm: Annotated[int, Field(ge=1, le=500)] | None = None


class PackIn(BaseModel):
    packages: list[PackageIn] = Field(min_length=1, max_length=20)
