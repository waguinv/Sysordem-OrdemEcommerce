"""Formatos do suporte padrão SysOrdem (contrato público, ADR-0037).

O botão "Preciso de ajuda" abre um chamado que o worker entrega assinado à SysOrdem Central.
Situação e resposta voltam assinadas pela Central e acendem o sino de quem abriu.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

Urgency = Literal["normal", "urgente"]
TicketStatus = Literal["novo", "em_analise", "resolvido"]
DeliveryStatus = Literal["enviando", "enviado", "falhou"]

# Código fixo da tela (ex.: `ECO-PED-01`); o catálogo é da faixa B.
ScreenCode = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{2,6}(-[A-Z0-9]{2,6}){1,3}$")]
# Rota modelo, nunca com o id do registro (ex.: `/painel/pedidos/[id]`).
ScreenPath = Annotated[str, StringConstraints(max_length=300, pattern=r"^/[A-Za-z0-9/_\-\[\].]*$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
RequiredText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=5, max_length=4000)
]

RATE_LIMIT_PER_HOUR = 10


class SupportChannelsOut(BaseModel):
    """O que o botão "Preciso de ajuda" pode oferecer agora."""

    central_ready: bool = Field(
        description="A plataforma está ligada à SysOrdem Central: dá para abrir chamado."
    )
    whatsapp_url: str | None = Field(
        default=None,
        description=(
            "Link `wa.me` do suporte já com nome e código da empresa e nome de quem pede. "
            "Vazio se a plataforma não configurou o número."
        ),
    )
    remote_ready: bool = Field(
        default=False,
        description="A plataforma está ligada ao SysOrdem Remote Support: mostra o cartão.",
    )


class SupportTicketCreate(BaseModel):
    """Chamado aberto pelo botão "Preciso de ajuda". Não escreva dados de clientes no relato."""

    screen_code: ScreenCode | None = Field(
        default=None, description="Código da tela de onde a pessoa veio."
    )
    screen_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    screen_path: ScreenPath | None = None
    app_version: Annotated[str, StringConstraints(max_length=40, pattern=r"^[\w.\-+]*$")] = ""
    urgency: Urgency = "normal"
    did_what: Text = Field(default="", description="O que estava fazendo.")
    expected: Text = Field(default="", description="O que esperava que acontecesse.")
    happened: RequiredText = Field(description="O que aconteceu (obrigatório).")


class SupportTicketOut(BaseModel):
    id: UUID
    protocol: str = Field(description="Número do chamado no Ordem+ (ex.: `ECO-3F9A1C`).")
    central_ref: str | None = Field(
        default=None,
        description="Número na SysOrdem Central (ex.: `CTR-00042`), depois de entregue.",
    )
    status: TicketStatus
    delivery: DeliveryStatus = Field(
        description="`enviando` até a Central receber; `falhou` se ela recusou ou desistimos."
    )
    urgency: Urgency
    screen_code: str | None
    screen_name: str
    happened: str
    reply: str | None = Field(default=None, description="Resposta da SysOrdem, quando houver.")
    unread: bool = Field(
        description="Tem novidade (situação ou resposta) que quem abriu ainda não viu."
    )
    requester_name: str
    mine: bool = Field(description="Foi aberto por quem está consultando.")
    created_at: datetime
    updated_at: datetime


class SupportTicketDetail(SupportTicketOut):
    did_what: str
    expected: str
    screen_path: str | None
    replied_at: datetime | None
    resolved_at: datetime | None


class SupportTicketPage(BaseModel):
    items: list[SupportTicketOut]
    next_cursor: str | None = None


class UnreadCount(BaseModel):
    count: int = Field(ge=0, description="Chamados de quem consulta com novidade não vista.")


class RemoteSupportLink(BaseModel):
    """Link da página de suporte remoto. Abra em outra aba; não guarde nem registre em log."""

    url: str = Field(description="Página de suporte do painel; o acesso vai depois do `#`.")
    expires_at: datetime
    ticket_number: int = Field(description="Número do chamado no painel de suporte remoto.")


class RemoteSupportStatus(BaseModel):
    """Situação do pedido aberto da empresa. Consulte no máximo a cada 15 s, com a tela visível."""

    open: bool = Field(description="Há pedido de suporte remoto aberto (menos de 8 h).")
    ticket_number: int | None = None
    device_registered: bool = Field(
        default=False, description="O computador já foi informado na página de suporte."
    )
    authorization_pending: bool = Field(
        default=False, description="O técnico pediu acesso e falta autorizar na página de suporte."
    )
    session_status: str | None = Field(default=None, max_length=30)
