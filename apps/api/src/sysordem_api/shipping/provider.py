"""Interface única de provedor de frete (19_EXPEDICAO_SPEC §4, ADR-0032).

O serviço só conversa com esta interface; o Melhor Envio é o primeiro adaptador e os testes usam
um adaptador falso com os mesmos formatos. A parte B acrescenta etiqueta e rastreio.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol


class ProviderError(Exception):
    """Provedor indisponível ou resposta inesperada: tente de novo depois."""


class ProviderAuthError(ProviderError):
    """Token recusado (autorização vencida ou revogada): a loja precisa conectar de novo."""


class ProviderRejected(ProviderError):
    """O provedor recusou os dados (422): não adianta repetir igual."""


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: datetime
    external_user_id: str
    account_label: str | None


@dataclass(frozen=True)
class Volume:
    weight_grams: int
    height_cm: int
    width_cm: int
    length_cm: int


@dataclass(frozen=True)
class QuoteRequest:
    from_zip: str
    to_zip: str
    volumes: tuple[Volume, ...]
    declared_value: Decimal


@dataclass(frozen=True)
class Option:
    service_id: str
    service: str
    company: str | None
    price: Decimal | None  # None: não atende
    days_min: int | None
    days_max: int | None
    error: str | None = None


@dataclass(frozen=True)
class Service:
    service_id: str
    service: str
    company: str | None


class ShippingProvider(Protocol):
    name: str  # identificador gravado no banco e usado nas rotas
    label: str
    connect_mode: Literal["oauth"]
    live_mode: bool

    def authorization_url(self, state: str) -> str: ...

    async def exchange_code(self, code: str) -> Tokens: ...

    async def refresh(self, refresh_token: str) -> Tokens: ...

    async def quote(self, access_token: str, req: QuoteRequest) -> list[Option]: ...

    async def services(self, access_token: str) -> list[Service]: ...

    async def aclose(self) -> None: ...
