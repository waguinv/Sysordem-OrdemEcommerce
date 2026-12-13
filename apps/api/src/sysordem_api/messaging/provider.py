"""Adaptadores de envio de mensagem (ADR-0011, ADR-0027).

`link` (wa.me) não envia nada: devolve o link que abre a conversa com o texto pronto. A API oficial
do WhatsApp Business entra aqui como outro adaptador, depois de homologada em sandbox.
"""

from typing import Protocol
from urllib.parse import quote

from sysordem_api.messaging.schemas import WhatsappMessageOut

COUNTRY_CODE = "55"


def international(phone: str) -> str:
    """Telefone brasileiro com DDD (10 ou 11 dígitos) no formato internacional, só dígitos."""
    return COUNTRY_CODE + phone


class MessagingProvider(Protocol):
    mode: str

    def compose(self, phone: str, text: str) -> WhatsappMessageOut: ...


class WaMeLink:
    mode = "link"

    def compose(self, phone: str, text: str) -> WhatsappMessageOut:
        to = international(phone)
        return WhatsappMessageOut(
            mode="link", to=to, text=text, url=f"https://wa.me/{to}?text={quote(text, safe='')}"
        )


def provider_for(mode: str) -> MessagingProvider:
    if mode == "link":
        return WaMeLink()
    raise ValueError(f"modo de mensagem desconhecido: {mode}")
