"""Formatos do frete (SHP-001 parte A, ADR-0032).

A loja conecta a conta do provedor (Melhor Envio é o primeiro) e cota o frete por volumes.
Só consulta: comprar etiqueta fica para a parte B, depois do teste no sandbox.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from sysordem_api.catalog.schemas import Money
from sysordem_api.parties.documents import normalize_zip
from sysordem_api.pricing.schemas import MoneyOut

ProviderName = Annotated[
    str,
    Field(
        pattern=r"^[a-z0-9_]{2,20}$",
        description="Identificador do provedor, como em `GET /shipping/providers`.",
        examples=["melhorenvio"],
    ),
]
AccountStatus = Literal["desconectada", "conectada", "expirada"]


def _zip(v: str | None) -> str | None:
    if v is None:
        return None
    z = normalize_zip(v)
    if z is None:
        raise ValueError("CEP com 8 dígitos")
    return z


ZipCode = Annotated[str, Field(max_length=10, description="CEP, com ou sem hífen.")]


# ---------- provedores e conta ----------


class ShippingProviderOut(BaseModel):
    name: ProviderName
    label: str = Field(description='Nome para mostrar, ex.: "Melhor Envio".')
    connect_mode: Literal["oauth"]


class ShippingAccountOut(BaseModel):
    provider: ProviderName | None = Field(description="Provedor conectado; `null` se nenhum.")
    status: AccountStatus = Field(
        description="`expirada`: a autorização venceu ou foi revogada; conecte de novo."
    )
    account_label: str | None = Field(description="Nome da conta no provedor, para conferência.")
    live_mode: bool | None = Field(description="`false`: ambiente de teste (sandbox).")
    connected_at: datetime | None
    connected_by: UUID | None
    configured: bool = Field(
        description="`false`: a plataforma ainda não configurou nenhum provedor de frete."
    )


class ShippingConnectIn(BaseModel):
    provider: ProviderName


class ShippingConnectOut(BaseModel):
    authorization_url: str = Field(
        description="Abra no navegador: o dono entra no provedor e autoriza. Vale 10 minutos."
    )


# ---------- origem ----------


class ShippingSettingsOut(BaseModel):
    origin_zip_code: str | None = Field(description="CEP de onde os volumes saem (8 dígitos).")


class ShippingSettingsUpdate(BaseModel):
    origin_zip_code: ZipCode

    _norm = field_validator("origin_zip_code")(_zip)


# ---------- cotação ----------


class VolumeIn(BaseModel):
    weight_grams: Annotated[int, Field(ge=1, le=30_000)]
    height_cm: Annotated[int, Field(ge=1, le=200)]
    width_cm: Annotated[int, Field(ge=1, le=200)]
    length_cm: Annotated[int, Field(ge=1, le=200)]


class QuoteIn(BaseModel):
    to_zip_code: ZipCode
    volumes: list[VolumeIn] = Field(min_length=1, max_length=20)
    declared_value: Money = Field(
        default=Decimal("0"), description="Valor declarado (seguro). 0: sem valor declarado."
    )

    _norm = field_validator("to_zip_code")(_zip)


class QuoteOption(BaseModel):
    service_id: str = Field(description="Identificador do serviço no provedor (para a etiqueta).")
    service: str = Field(description='Ex.: "PAC", "SEDEX", ".Package".')
    company: str | None = Field(description='Transportadora, ex.: "Correios", "Jadlog".')
    available: bool
    price: MoneyOut | None = Field(description="Preço total; `null` se não atende.")
    delivery_days_min: int | None
    delivery_days_max: int | None
    unavailable_reason: str | None = Field(
        description="Motivo do provedor quando não atende (texto curto, até 200 caracteres)."
    )


class QuoteOut(BaseModel):
    provider: ProviderName
    live_mode: bool = Field(description="`false`: preços do sandbox, não valem de verdade.")
    from_zip_code: str
    to_zip_code: str
    options: list[QuoteOption] = Field(description="Disponíveis primeiro, do mais barato.")
