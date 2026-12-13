"""Contrato das mensagens por WhatsApp (MSG-001, ADR-0027)."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from sysordem_api.parties.documents import normalize_phone

WhatsappMode = Literal["link"]


class MessagingSettingsOut(BaseModel):
    whatsapp_number: str | None = Field(
        description="WhatsApp da loja com DDD, só dígitos (10 ou 11). Nulo enquanto não informado.",
        examples=["11987654321"],
    )
    mode: WhatsappMode = Field(
        description=(
            "Como a mensagem sai. `link`: abre a conversa no WhatsApp com o texto pronto e a "
            "pessoa toca em enviar (wa.me, gratuito). É o único modo por enquanto."
        )
    )
    official_api_available: bool = Field(
        description=(
            "Se a API oficial do WhatsApp Business pode ser ligada. Falso até ela ser homologada "
            "(ADR-0011): sem ela, tudo funciona por link."
        )
    )


class MessagingSettingsUpdate(BaseModel):
    whatsapp_number: str | None = Field(
        default=None,
        max_length=20,
        description=(
            'Com DDD, ex.: "(11) 98765-4321"; aceita +55. Sai só com dígitos. '
            "`null` apaga o número."
        ),
    )

    @field_validator("whatsapp_number")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        phone = normalize_phone(v)
        if phone is None:
            raise ValueError("telefone com DDD: 10 ou 11 dígitos")
        return phone


class WhatsappMessageOut(BaseModel):
    mode: WhatsappMode = Field(
        description="Modo usado. `link`: abrir `url`; nada é enviado sozinho."
    )
    to: str = Field(
        description="Número de destino no formato internacional, só dígitos.",
        examples=["5511987654321"],
    )
    text: str = Field(
        description="Texto pronto da mensagem, montado no servidor com os dados do pedido."
    )
    url: str = Field(
        description="Link que abre a conversa com o texto já escrito.",
        examples=["https://wa.me/5511987654321?text=Ol%C3%A1"],
    )
