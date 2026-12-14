"""Formatos das formas de entrega da loja (SHP-002, ADR-0034).

Cada empresa liga o que oferece: retirada, entrega própria por faixas de CEP e transportadora
(serviços do provedor conectado). O servidor calcula as opções e o frete grátis; a tela só mostra.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from sysordem_api.catalog.schemas import Money
from sysordem_api.pricing.schemas import MoneyOut
from sysordem_api.shipping.schemas import ProviderName, VolumeIn, ZipCode, _zip

DeliveryKind = Literal["retirada", "entrega_propria", "transportadora"]
FreeShippingTarget = Literal["entrega_propria", "transportadora"]
CarrierStatus = Literal[
    "ok",
    "desligada",
    "frete_indisponivel",
    "conta_nao_conectada",
    "conta_expirada",
    "origem_nao_configurada",
    "sem_cep",
    "sem_pacote",
    "provedor_recusou",
    "provedor_fora_do_ar",
]
Days = Annotated[int, Field(ge=0, le=30)]
ServiceId = Annotated[str, Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_.-]+$")]

MAX_ZONES = 100


# ---------- configuração ----------


class PickupConfig(BaseModel):
    enabled: bool = False
    instructions: str | None = Field(
        default=None,
        max_length=300,
        description="Endereço e horário para retirar, mostrados ao cliente.",
    )
    ready_in_days: Days = Field(default=0, description="Dias até ficar pronto para retirar.")


class LocalDeliveryConfig(BaseModel):
    enabled: bool = Field(
        default=False,
        description="Entrega própria (motoboy, carro). Faixas de CEP em `/delivery-zones`.",
    )


class CarrierConfig(BaseModel):
    enabled: bool = Field(
        default=False, description="Serviços da transportadora do provedor conectado."
    )
    services: list[ServiceId] = Field(
        default_factory=list,
        max_length=50,
        description=(
            "Ids dos serviços a mostrar, como em `GET /delivery-settings/carrier-services`. "
            "Vazia: todos."
        ),
    )
    extra_fee: Money = Field(
        default=Decimal("0"), description="Acréscimo fixo por envio (embalagem, manuseio)."
    )
    extra_days: Days = Field(default=0, description="Dias a mais de manuseio, somados ao prazo.")

    @field_validator("services")
    @classmethod
    def _sem_repetir(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("serviço repetido")
        return v


class FreeShippingConfig(BaseModel):
    min_amount: Money | None = Field(
        default=None, description="Subtotal mínimo para frete grátis. `null`: sem frete grátis."
    )
    applies_to: list[FreeShippingTarget] = Field(
        default_factory=list,
        max_length=2,
        description=(
            "`entrega_propria`: a taxa da faixa vira zero. `transportadora`: só a opção mais "
            "barata vira zero."
        ),
    )

    @model_validator(mode="after")
    def _coerente(self) -> Self:
        if len(set(self.applies_to)) != len(self.applies_to):
            raise ValueError("tipo repetido em applies_to")
        if self.min_amount is not None and not self.applies_to:
            raise ValueError("diga a quais tipos o frete grátis se aplica")
        return self


class PackageConfig(VolumeIn):
    """Pacote padrão: usado para cotar quando ainda não há volumes medidos."""


class DeliverySettingsUpdate(BaseModel):
    pickup: PickupConfig = Field(default_factory=PickupConfig)
    local_delivery: LocalDeliveryConfig = Field(default_factory=LocalDeliveryConfig)
    carrier: CarrierConfig = Field(default_factory=CarrierConfig)
    free_shipping: FreeShippingConfig = Field(default_factory=FreeShippingConfig)
    default_package: PackageConfig | None = Field(
        default=None,
        description="Peso e medidas do pacote padrão. Sem ele, a cotação precisa de volumes.",
    )


class DeliverySettingsOut(DeliverySettingsUpdate):
    updated_at: datetime | None = Field(description="`null`: nunca configurado (tudo desligado).")
    updated_by: UUID | None


class CarrierServiceOut(BaseModel):
    service_id: ServiceId
    service: str = Field(description='Ex.: "PAC", "SEDEX", ".Package".')
    company: str | None = Field(description='Transportadora, ex.: "Correios", "Jadlog".')


class CarrierServicesOut(BaseModel):
    provider: ProviderName
    live_mode: bool
    services: list[CarrierServiceOut]


# ---------- faixas de CEP (entrega própria) ----------


class DeliveryZoneIn(BaseModel):
    name: str = Field(min_length=1, max_length=60, examples=["Centro e bairros próximos"])
    zip_start: ZipCode
    zip_end: ZipCode
    fee: Money = Field(description="Taxa de entrega da faixa.")
    days_min: Days = 0
    days_max: Days = 0
    active: bool = True

    _norm = field_validator("zip_start", "zip_end")(_zip)

    @field_validator("name")
    @classmethod
    def _nome(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("nome vazio")
        return v

    @model_validator(mode="after")
    def _faixa(self) -> Self:
        if self.zip_start > self.zip_end:
            raise ValueError("CEP inicial maior que o final")
        if self.days_min > self.days_max:
            raise ValueError("prazo mínimo maior que o máximo")
        return self


class DeliveryZoneOut(BaseModel):
    id: UUID
    name: str
    zip_start: str
    zip_end: str
    fee: MoneyOut
    days_min: int
    days_max: int
    active: bool
    updated_at: datetime


# ---------- opções calculadas ----------


class DeliveryOptionsIn(BaseModel):
    to_zip_code: ZipCode | None = Field(
        default=None, description="CEP de destino. Sem ele, só a retirada aparece."
    )
    subtotal: Money = Field(description="Subtotal dos produtos, para o frete grátis.")
    volumes: list[VolumeIn] | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description="Volumes medidos. Sem eles, usa o pacote padrão da loja.",
    )

    _norm = field_validator("to_zip_code")(_zip)


class DeliveryOptionOut(BaseModel):
    id: str = Field(
        description=(
            "Identificador estável da opção: `retirada`, `zona:<uuid>` ou `<provedor>:<serviço>`. "
            "O checkout envia este id; o servidor recalcula o preço."
        ),
        examples=["retirada", "melhorenvio:1"],
    )
    kind: DeliveryKind
    label: str = Field(description='Nome para mostrar, ex.: "Retirar na loja", "PAC".')
    company: str | None = Field(description="Transportadora, quando houver.")
    price: MoneyOut = Field(description="Preço final (0 quando grátis).")
    original_price: MoneyOut | None = Field(
        description="Preço antes do frete grátis; `null` quando não houve desconto."
    )
    free: bool
    days_min: int | None
    days_max: int | None
    instructions: str | None = Field(description="Instruções da retirada.")


class DeliveryOptionsOut(BaseModel):
    to_zip_code: str | None
    options: list[DeliveryOptionOut] = Field(
        description="Retirada primeiro; depois do mais barato."
    )
    carrier_status: CarrierStatus = Field(
        description=(
            "Situação da transportadora. Diferente de `ok`, as opções dela não aparecem e as "
            "outras continuam; a tela mostra o caminho para resolver."
        )
    )
    live_mode: bool | None = Field(
        description="`false`: preços do sandbox. `null`: sem transportadora."
    )
