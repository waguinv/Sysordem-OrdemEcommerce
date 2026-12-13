"""Formatos de pagamentos (contrato público, ADR-0023).

Cada loja escolhe o provedor (Mercado Pago é o primeiro; outros entram como adaptadores, sem
mudar estas rotas). O backend nunca confia no navegador nem no corpo do webhook para dar um
pagamento como pago: consulta o provedor com o token da empresa antes de confirmar o pedido.
"""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, model_validator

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
PaymentMethod = Literal["pix", "cartao_credito"]
FailureReason = Literal[
    "saldo_insuficiente",
    "dados_incorretos",
    "autorizar_com_banco",
    "cartao_bloqueado",
    "recusado_por_seguranca",
    "pagamento_duplicado",
    "muitas_tentativas",
    "recusado",
]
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


class CheckoutConfigOut(BaseModel):
    provider: ProviderName | None = Field(description="Provedor conectado; `null` se nenhum.")
    methods: list[PaymentMethod] = Field(
        description=(
            "Formas que dá para cobrar agora. Vazia sem conta conectada (ou expirada). "
            "`cartao_credito` só aparece se a conta tem chave pública."
        )
    )
    public_key: str | None = Field(
        description=(
            "Chave pública da conta conectada, para o formulário seguro do provedor gerar o token "
            "do cartão no navegador (Mercado Pago: SDK JS). Não é segredo."
        )
    )
    max_installments: int = Field(description="Máximo de parcelas aceito pela API.")
    live_mode: bool | None


# ---------- cobrança ----------


class CardIn(BaseModel):
    token: Annotated[str, Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")] = Field(
        description=(
            "Token de uso único gerado pelo formulário seguro do provedor no navegador. O número "
            "do cartão nunca é enviado à API. Não fica gravado."
        )
    )
    payment_method_id: Annotated[str, Field(pattern=r"^[a-z0-9_]{2,30}$")] = Field(
        description='Bandeira informada pelo formulário do provedor, ex.: "visa", "master".'
    )
    installments: Annotated[int, Field(ge=1, le=12)] = Field(
        default=1, description="Parcelas escolhidas no formulário (1 a 12)."
    )


class PaymentCreate(BaseModel):
    method: PaymentMethod = "pix"
    card: CardIn | None = Field(
        default=None, description="Obrigatório com `cartao_credito`; proibido com `pix`."
    )
    payer_cpf: Annotated[str, Field(pattern=r"^[0-9]{11}$")] | None = Field(
        default=None,
        description="CPF do pagador, só números (opcional; cartão). Não é gravado.",
    )

    @model_validator(mode="after")
    def _card_matches_method(self) -> Self:
        if (self.method == "cartao_credito") != (self.card is not None):
            raise ValueError("`card` é obrigatório com `cartao_credito` e proibido com `pix`")
        return self

    payer_email: Annotated[EmailStr, Field(max_length=320)] | None = Field(
        default=None,
        description=(
            "E-mail do pagador (o Mercado Pago exige). Sem ele, usa o do cliente do pedido; "
            "sem nenhum dos dois → 422 `email_pagador_obrigatorio`. Não fica gravado."
        ),
    )


class CardOut(BaseModel):
    brand: str = Field(description='Bandeira, ex.: "visa".')
    installments: int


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
    pix: PixOut | None = Field(description="Só Pix, enquanto `pendente`.")
    card: CardOut | None = Field(default=None, description="Só cartão.")
    failure_reason: FailureReason | None = Field(
        default=None,
        description=(
            "Cartão recusado (`falhou`): motivo resumido para a tela explicar. Detalhes do "
            "provedor "
            "não são expostos."
        ),
    )
    expires_at: datetime | None
    paid_at: datetime | None
    refunded_at: datetime | None
    live_mode: bool
    created_at: datetime


class RefundIn(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=200)]
