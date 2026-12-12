"""Formatos de clientes e fornecedores (contrato público, ADR-0021).

Documento, telefone e CEP entram com ou sem pontuação e saem só com dígitos (e letras, no
CNPJ alfanumérico). O tipo de pessoa (`pf`/`pj`) não muda depois do cadastro: ele decide se o
documento é CPF ou CNPJ.
"""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from sysordem_api.parties.documents import (
    cnpj_valido,
    cpf_valido,
    normalize_document,
    normalize_phone,
    normalize_zip,
)

MAX_ADDRESSES = 5

PartyKind = Literal["pf", "pj"]
PartyStatus = Literal["ativo", "inativo"]
UF = Literal[
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]  # fmt: skip
Name = Annotated[str, Field(min_length=2, max_length=120)]
Notes = Annotated[str, Field(max_length=1000)]
Reason = Annotated[str, Field(min_length=3, max_length=200)]
Document = Annotated[
    str,
    Field(
        max_length=20,
        description=(
            "CPF (pessoa física) ou CNPJ (pessoa jurídica, numérico ou alfanumérico), com ou "
            "sem pontuação. Sai sem pontuação."
        ),
    ),
]
Phone = Annotated[
    str,
    Field(max_length=20, description='Com DDD, ex.: "(11) 98765-4321". Sai só com dígitos.'),
]


def _strip(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


def _name(v: str) -> str:
    v = " ".join(v.split())
    if len(v) < 2:
        raise ValueError("use pelo menos 2 caracteres")
    return v


def _document(v: str | None) -> str | None:
    if v is None:
        return None
    v = normalize_document(v)
    return v or None


def _phone(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    phone = normalize_phone(v)
    if phone is None:
        raise ValueError("telefone com DDD: 10 ou 11 dígitos")
    return phone


def check_document(kind: str, document: str | None) -> None:
    if document is None:
        return
    if kind == "pf" and not cpf_valido(document):
        raise ValueError("CPF inválido")
    if kind == "pj" and not cnpj_valido(document):
        raise ValueError("CNPJ inválido")


def _not_null(model: BaseModel, fields: tuple[str, ...]) -> None:
    """No PATCH, `null` só apaga campo opcional; obrigatório enviado como null é erro."""
    bad = [f for f in fields if f in model.model_fields_set and getattr(model, f) is None]
    if bad:
        raise ValueError(f"não pode ser nulo: {', '.join(bad)}")


# ---------- endereço ----------


class AddressIn(BaseModel):
    label: Annotated[str, Field(max_length=30)] | None = Field(
        default=None, description='Apelido, ex.: "Casa", "Loja".'
    )
    zip_code: Annotated[str, Field(max_length=10, description="CEP, com ou sem hífen.")]
    street: Annotated[str, Field(min_length=2, max_length=120)]
    number: Annotated[
        str, Field(min_length=1, max_length=10, description='Use "S/N" se não houver.')
    ]
    complement: Annotated[str, Field(max_length=60)] | None = None
    district: Annotated[str, Field(min_length=2, max_length=60)]
    city: Annotated[str, Field(min_length=2, max_length=60)]
    state: UF
    is_default: bool = False

    _norm = field_validator("label", "street", "number", "complement", "district", "city")(_strip)

    @field_validator("zip_code")
    @classmethod
    def _zip(cls, v: str) -> str:
        z = normalize_zip(v)
        if z is None:
            raise ValueError("CEP com 8 dígitos")
        return z


class AddressOut(BaseModel):
    id: UUID
    label: str | None
    zip_code: str
    street: str
    number: str
    complement: str | None
    district: str
    city: str
    state: UF
    is_default: bool


def _addresses(v: list[AddressIn] | None) -> list[AddressIn] | None:
    if v is not None and sum(a.is_default for a in v) > 1:
        raise ValueError("só um endereço pode ser o principal")
    return v


# ---------- cliente ----------


class CustomerCreate(BaseModel):
    kind: PartyKind = "pf"
    name: Name
    trade_name: Annotated[str, Field(max_length=120)] | None = Field(
        default=None, description="Nome fantasia; só pessoa jurídica."
    )
    document: Document | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    phone_is_whatsapp: bool = False
    notes: Notes | None = None
    accepts_marketing: bool = Field(
        default=False,
        description=(
            "Consentimento para receber ofertas. Fica registrado com data; desmarcar a "
            "qualquer momento."
        ),
    )
    price_list_id: UUID | None = Field(
        default=None, description="Lista de preço personalizada e ativa (ADR-0020)."
    )
    addresses: list[AddressIn] = Field(default_factory=list, max_length=MAX_ADDRESSES)

    _n = field_validator("name")(_name)
    _s = field_validator("trade_name", "notes")(_strip)
    _d = field_validator("document")(_document)
    _p = field_validator("phone")(_phone)
    _a = field_validator("addresses")(_addresses)

    @model_validator(mode="after")
    def _regras(self) -> Self:
        check_document(self.kind, self.document)
        if self.kind == "pf" and self.trade_name:
            raise ValueError("nome fantasia é só para pessoa jurídica")
        return self


class CustomerUpdate(BaseModel):
    """Só os campos enviados mudam; `null` apaga um campo opcional.

    `addresses`, quando enviado, substitui a lista inteira. Trocar um documento já cadastrado
    exige `clientes.documento`.
    """

    name: Name | None = None
    trade_name: Annotated[str, Field(max_length=120)] | None = None
    document: Document | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    phone_is_whatsapp: bool | None = None
    notes: Notes | None = None
    accepts_marketing: bool | None = None
    price_list_id: UUID | None = None
    status: PartyStatus | None = None
    addresses: list[AddressIn] | None = Field(default=None, max_length=MAX_ADDRESSES)

    _n = field_validator("name")(lambda v: None if v is None else _name(v))
    _s = field_validator("trade_name", "notes")(_strip)
    _d = field_validator("document")(_document)
    _p = field_validator("phone")(_phone)
    _a = field_validator("addresses")(_addresses)

    @model_validator(mode="after")
    def _obrigatorios(self) -> Self:
        _not_null(
            self,
            ("name", "phone_is_whatsapp", "accepts_marketing", "status", "addresses"),
        )
        return self


class CustomerOut(BaseModel):
    id: UUID
    kind: PartyKind
    name: str
    trade_name: str | None
    document: str | None = Field(
        description=(
            "Sem pontuação. CPF mascarado (`***.456.789-**`) para quem não tem "
            "`clientes.documento`; CNPJ sempre inteiro (dado público da empresa)."
        )
    )
    document_masked: bool
    email: str | None
    phone: str | None
    phone_is_whatsapp: bool
    notes: str | None
    accepts_marketing: bool
    marketing_consent_at: datetime | None = Field(
        description="Quando o consentimento foi dado ou retirado pela última vez."
    )
    price_list_id: UUID | None
    status: PartyStatus
    anonymized_at: datetime | None
    addresses: list[AddressOut] = Field(description="O principal primeiro.")
    created_at: datetime
    updated_at: datetime


class CustomerSummary(BaseModel):
    id: UUID
    kind: PartyKind
    name: str
    trade_name: str | None
    document: str | None = Field(description="Mascarado como em `CustomerOut`.")
    document_masked: bool
    email: str | None
    phone: str | None
    price_list_id: UUID | None
    status: PartyStatus


class CustomerPage(BaseModel):
    items: list[CustomerSummary]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")


class AnonymizeIn(BaseModel):
    reason: Reason = Field(description='Ex.: "Pedido do titular em 12/12/2026 por e-mail".')


# ---------- fornecedor ----------


class SupplierCreate(BaseModel):
    kind: PartyKind = "pj"
    name: Name
    trade_name: Annotated[str, Field(max_length=120)] | None = None
    document: Document | None = None
    contact_name: Annotated[str, Field(max_length=80)] | None = Field(
        default=None, description="Pessoa de contato (vendedor, representante)."
    )
    email: EmailStr | None = None
    phone: Phone | None = None
    notes: Notes | None = None

    _n = field_validator("name")(_name)
    _s = field_validator("trade_name", "contact_name", "notes")(_strip)
    _d = field_validator("document")(_document)
    _p = field_validator("phone")(_phone)

    @model_validator(mode="after")
    def _regras(self) -> Self:
        check_document(self.kind, self.document)
        return self


class SupplierUpdate(BaseModel):
    """Só os campos enviados mudam; `null` apaga um campo opcional."""

    name: Name | None = None
    trade_name: Annotated[str, Field(max_length=120)] | None = None
    document: Document | None = None
    contact_name: Annotated[str, Field(max_length=80)] | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    notes: Notes | None = None
    status: PartyStatus | None = None

    _n = field_validator("name")(lambda v: None if v is None else _name(v))
    _s = field_validator("trade_name", "contact_name", "notes")(_strip)
    _d = field_validator("document")(_document)
    _p = field_validator("phone")(_phone)

    @model_validator(mode="after")
    def _obrigatorios(self) -> Self:
        _not_null(self, ("name", "status"))
        return self


class SupplierOut(BaseModel):
    id: UUID
    kind: PartyKind
    name: str
    trade_name: str | None
    document: str | None
    contact_name: str | None
    email: str | None
    phone: str | None
    notes: str | None
    status: PartyStatus
    created_at: datetime
    updated_at: datetime


class SupplierSummary(BaseModel):
    id: UUID
    kind: PartyKind
    name: str
    trade_name: str | None
    document: str | None
    phone: str | None
    status: PartyStatus


class SupplierPage(BaseModel):
    items: list[SupplierSummary]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")
