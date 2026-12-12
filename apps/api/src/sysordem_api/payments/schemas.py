"""Formatos de pagamentos (contrato público, ADR-0023).

Cada loja escolhe o provedor (Mercado Pago é o primeiro; outros entram como adaptadores, sem
mudar estas rotas). O backend nunca confia no navegador nem no corpo do webhook para dar um
pagamento como pago: consulta o provedor com o token da empresa antes de confirmar o pedido.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from sysordem_api.pricing.schemas import MoneyOut

ProviderName = Annotated[
    str,
    Field(
        pattern=r"^[a-z0-9_]{2,20}$",
        description="Identificador do provedor, como em `GET /payments/providers`.",
        examples=["mercadopago"],
    ),
]
ConnectMode = Literal["oauth"]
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


# ---------- provedores ----------


class ProviderOut(BaseModel):
    name: ProviderName
    label: str = Field(description='Nome para mostrar, ex.: "Mercado Pago".')
    methods: list[PaymentMethod] = Field(description="Formas de pagamento já suportadas.")
    connect_mode: ConnectMode = Field(
        description="`oauth`: a loja conecta em 1 clique, entrando no site do provedor."
    )


# ---------- conta ----------


class PaymentAccountOut(BaseModel):
    provider: ProviderName | None = Field(description="Provedor escolhido; `null` se nenhum.")
    status: AccountStatus = Field(
        description="`expirada`: a autorização venceu ou foi revogada no provedor; conecte de novo."
    )
    account_label: str | None = Field(
        description="Como o provedor identifica a conta (apelido), para conferência."
    )
    live_mode: bool | None = Field(
        description="`false`: credenciais de teste (sandbox). Nunca aceita dinheiro de verdade."
    )
    connected_at: datetime | None
    connected_by: UUID | None
    configured: bool = Field(
        description=(
            "A plataforma tem ao menos um provedor configurado. `false`: conectar responde 409 "
            "`pagamentos_indisponiveis`."
        )
    )


class ConnectIn(BaseModel):
    provider: ProviderName


class ConnectOut(BaseModel):
    authorization_url: str = Field(
        description=(
            "Abra no navegador: o dono entra no site do provedor e autoriza. Vale 10 minutos e "
            "uma vez só."
        )
    )


# ---------- cobrança ----------


class PaymentCreate(BaseModel):
    method: PaymentMethod = "pix"
    payer_email: Annotated[EmailStr, Field(max_length=320)] | None = Field(
        default=None,
        description=(
            "E-mail do pagador (o Mercado Pago exige). Sem ele, usa o do cliente do pedido; "
            "sem nenhum dos dois → 422 `email_pagador_obrigatorio`. Não fica gravado."
        ),
    )


class PixOut(BaseModel):
    qr_code: str = Field(description="Pix copia e cola.")
    qr_code_base64: str | None = Field(description="Imagem PNG do QR em base64.")
    ticket_url: str | None = Field(description="Página do provedor com as instruções.")


class PaymentOut(BaseModel):
    id: UUID
    order_id: UUID
    provider: ProviderName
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
