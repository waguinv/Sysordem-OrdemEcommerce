"""Formatos da expedição (FUL-001, ADR-0030 e ADR-0031).

Uma tarefa por pedido confirmado. Separar e conferir por leitura do código (EAN, código interno
ou SKU); faltas esperam a decisão do gestor; volumes fechados levam o pedido para `embalado`.
Depois: romaneio (entrega) ou código de retirada (balcão).
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from sysordem_api.stock.schemas import Quantity, QuantityOut

TaskStatus = Literal[
    "a_separar",
    "separando",
    "com_falta",
    "a_conferir",
    "conferindo",
    "embalado",
    "despachado",
    "retirado",
    "cancelado",
]
Stage = Literal["separar", "conferir", "decidir", "despachar"]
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
    code: str = Field(
        description="Etiqueta do volume: `<número do pedido>-<volume>`, ex.: `1042-2`."
    )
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
    pickup_code: str | None = Field(
        description=(
            "Retirada embalada: código de 6 dígitos para o cliente apresentar no balcão. Some "
            "depois de usado ou se o pedido for cancelado."
        )
    )
    manifest_id: UUID | None = Field(description="Romaneio ativo em que o pedido está.")
    finished_at: datetime | None = Field(description="Quando saiu no romaneio ou foi retirado.")
    finished_by: UUID | None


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


# ---------- romaneio (ADR-0031 §2) ----------

ManifestStatus = Literal["aberto", "despachado", "cancelado"]


class ManifestCreate(BaseModel):
    carrier: Annotated[str, Field(min_length=2, max_length=60)] = Field(
        description='Transportadora ou entregador, ex.: "Motoboy João".'
    )
    note: Annotated[str, Field(max_length=200)] | None = None


class ManifestOrderOut(BaseModel):
    order_id: UUID
    order_number: int
    customer_name: str | None
    packages_total: int
    packages_scanned: list[int] = Field(description="Números dos volumes já lidos.")
    complete: bool = Field(description="Todos os volumes do pedido foram lidos.")


class ManifestSummary(BaseModel):
    id: UUID
    carrier: str
    status: ManifestStatus
    orders_count: int
    packages_count: int
    created_at: datetime
    dispatched_at: datetime | None


class ManifestOut(ManifestSummary):
    note: str | None
    created_by: UUID | None
    orders: list[ManifestOrderOut]
    dispatched_by: UUID | None
    received_by: str | None = Field(description="Quem recebeu os volumes (informado na saída).")
    cancelled_at: datetime | None
    cancel_reason: str | None


class ManifestScanIn(BaseModel):
    code: Annotated[str, Field(min_length=3, max_length=20)] = Field(
        description="Código do volume lido na etiqueta, ex.: `1042-2`."
    )


class DispatchIn(BaseModel):
    received_by: Annotated[str, Field(min_length=2, max_length=80)] | None = None


class CancelManifestIn(BaseModel):
    reason: Reason


# ---------- retirada (ADR-0031 §3) ----------


class PickupIn(BaseModel):
    code: Annotated[str, Field(pattern=r"^\s*\d{6}\s*$")] = Field(
        description="Código de retirada de 6 dígitos apresentado pelo cliente."
    )
