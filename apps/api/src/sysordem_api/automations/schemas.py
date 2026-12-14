"""Formatos das automações (contrato público, ADR-0036).

A empresa liga os avisos e escolhe quais eventos vão para o n8n. O sistema grava cada evento
na caixa de saída e o worker entrega assinado (HMAC) no endereço da plataforma.
"""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

EventType = Literal["pedido.novo", "pagamento.confirmado", "estoque.baixo", "resumo.diario"]
EventTypeOut = Literal[
    "pedido.novo", "pagamento.confirmado", "estoque.baixo", "resumo.diario", "teste"
]
DeliveryStatus = Literal["pendente", "entregue", "falhou"]
ALL_EVENTS: tuple[EventType, ...] = (
    "pedido.novo",
    "pagamento.confirmado",
    "estoque.baixo",
    "resumo.diario",
)
DEFAULT_LOW_STOCK = 2
DEFAULT_SUMMARY_HOUR = 20


class AutomationSettingsUpdate(BaseModel):
    """Troca a configuração inteira (envie o formulário todo)."""

    enabled: bool = False
    events: list[EventType] = Field(default_factory=lambda: list(ALL_EVENTS), max_length=4)
    notify_email: EmailStr | None = Field(
        default=None, description="Quem recebe os avisos. Obrigatório para ligar."
    )
    low_stock_threshold: Annotated[int, Field(ge=0, le=999)] = Field(
        default=DEFAULT_LOW_STOCK,
        description="Avisa quando o disponível de uma variante cai para este valor ou menos.",
    )
    daily_summary_hour: Annotated[int, Field(ge=0, le=23)] = Field(
        default=DEFAULT_SUMMARY_HOUR, description="Hora do resumo do dia (horário de Brasília)."
    )

    @field_validator("events")
    @classmethod
    def _sem_repetir(cls, v: list[EventType]) -> list[EventType]:
        if len(v) != len(set(v)):
            raise ValueError("evento repetido")
        return v

    @model_validator(mode="after")
    def _email_para_ligar(self) -> Self:
        if self.enabled and self.notify_email is None:
            raise ValueError("informe o e-mail que recebe os avisos para ligar")
        if self.enabled and not self.events:
            raise ValueError("escolha ao menos um evento para ligar")
        return self


class AutomationSettingsOut(BaseModel):
    enabled: bool
    events: list[EventType]
    notify_email: str | None
    low_stock_threshold: int
    daily_summary_hour: int
    platform_ready: bool = Field(
        description=(
            "`false` quando a plataforma ainda não tem o endereço do n8n: nada é enviado, "
            "mesmo ligado."
        )
    )
    updated_at: datetime | None
    updated_by: UUID | None


class AutomationEventOut(BaseModel):
    id: UUID
    type: EventTypeOut
    status: DeliveryStatus
    attempts: int
    last_error: str | None = Field(
        description='Resumo do último erro, ex.: "HTTP 500" ou "sem resposta". Sem dados.'
    )
    created_at: datetime
    delivered_at: datetime | None
    next_attempt_at: datetime | None = Field(description="`null` se entregue ou se falhou.")


class AutomationEventPage(BaseModel):
    items: list[AutomationEventOut]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")
