"""Formatos de pagamentos (contrato público, ADR-0023).

O backend nunca confia no navegador nem no corpo do webhook para dar um pagamento como pago:
consulta o provedor com o token da empresa antes de confirmar o pedido.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from sysordem_api.pricing.schemas import MoneyOut

Provider = Literal["mercadopago"]
AccountStatus = Literal["desconectada", "conectada", "expirada"]
PaymentMethod = Literal["pix"]
PaymentStatus = Literal[
    "pendente",
    "aprovado",
    "cancelado",
    "expirado",
    "estorno_solicitado",
    "estornado",
    "falhou",
]


# ---------- conta ----------


class PaymentAccountOut(BaseModel):
    provider: Provider
    status: AccountStatus = Field(
        description=(
            "`expirada`: a autorização venceu ou foi revogada no Mercado Pago; conecte de novo."
        )
    )
    account_label: str | None = Field(
        description="Como o Mercado Pago identifica a conta (apelido), para conferência."
    )
    live_mode: bool | None = Field(
        description="`false`: credenciais de teste (sandbox). Nunca aceita dinheiro de verdade."
    )
    connected_at: datetime | None
    connected_by: UUID | None
    configured: bool = Field(
        description=(
            "A plataforma tem a aplicação do Mercado Pago configurada. `false`: conectar "
            "responde 409 `pagamentos_indisponiveis`."
        )
    )


class ConnectOut(BaseModel):
    authorization_url: str = Field(
        description=(
            "Abra no navegador: o dono entra no Mercado Pago e autoriza. Vale 10 minutos e uma "
            "vez só."
        )
    )


# ---------- cobrança ----------


class PaymentCreate(BaseModel):
    method: PaymentMethod = "pix"
    payer_email: Annotated[EmailStr, Field(max_length=320)] | None = Field(
        default=None,
        description=(
            "E-mail do pagador, exigido pelo Mercado Pago. Sem ele, usa o do cliente do pedido; "
            "sem nenhum dos dois → 422 `email_pagador_obrigatorio`. Não fica gravado."
        ),
    )


class PixOut(BaseModel):
    qr_code: str = Field(description="Pix copia e cola.")
    qr_code_base64: str | None = Field(description="Imagem PNG do QR em base64.")
    ticket_url: str | None = Field(description="Página do Mercado Pago com as instruções.")


class PaymentOut(BaseModel):
    id: UUID
    order_id: UUID
    provider: Provider
    method: PaymentMethod
    status: PaymentStatus = Field(
        description=(
            "`aprovado` só depois de conferido no provedor. `estorno_solicitado`: o dinheiro "
            "está sendo devolvido (ou a devolução falhou e pode ser repetida)."
        )
    )
    amount: MoneyOut
    pix: PixOut | None = Field(description="Só enquanto `pendente`.")
    expires_at: datetime | None
    paid_at: datetime | None
    refunded_at: datetime | None
    live_mode: bool
    created_at: datetime


class RefundIn(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=200)]
