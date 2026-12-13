"""Formatos de entrada e saída do catálogo (contrato público, ADR-0018)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    WithJsonSchema,
    field_validator,
    model_validator,
)

MONEY_PATTERN = r"^\d{1,10}(\.\d{1,2})?$"


def _money_as_text(v: object) -> object:
    """Dinheiro chega como texto ("59.90"): número JSON passaria por float e perderia centavos."""
    if isinstance(v, bool | int | float):
        raise ValueError('envie o valor como texto, ex.: "59.90"')
    return v


# Dinheiro: decimal com 2 casas, nunca float. No JSON, entra e sai como string ("59.90").
Money = Annotated[
    Decimal,
    BeforeValidator(_money_as_text),
    Field(max_digits=12, decimal_places=2, ge=0),
    WithJsonSchema(
        {"type": "string", "pattern": MONEY_PATTERN, "description": 'Valor em reais, ex.: "59.90".'}
    ),
]
Unit = Literal["un", "par", "cx", "pct", "kg", "g", "m", "cm", "l", "ml"]
Status = Literal["ativo", "inativo"]
Swatch = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$", description="Cor de amostra #RRGGBB.")]
Name40 = Annotated[str, Field(min_length=1, max_length=40)]

MAX_ATTRIBUTES_PER_PRODUCT = 3
MAX_VARIANTS_PER_PRODUCT = 200


def _strip(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("não pode ficar em branco")
    return v


def gtin_valido(code: str) -> bool:
    """EAN-8, EAN-13 (UPC-A como 12) ou GTIN-14 com dígito verificador correto."""
    if not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    *body, check = (int(c) for c in code)
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


# ---------- atributos ----------


class AttributeValueIn(BaseModel):
    value: Name40
    swatch: Swatch | None = None

    _norm = field_validator("value")(_strip)


class AttributeValueOut(BaseModel):
    id: UUID
    value: str
    swatch: str | None
    position: int


class AttributeCreate(BaseModel):
    name: Name40
    values: list[AttributeValueIn] = Field(min_length=1, max_length=100)

    _norm = field_validator("name")(_strip)

    @model_validator(mode="after")
    def _sem_repetidos(self) -> "AttributeCreate":
        _check_unique([v.value for v in self.values])
        return self


class AttributeUpdate(BaseModel):
    name: Name40

    _norm = field_validator("name")(_strip)


class AttributeValuesAdd(BaseModel):
    values: list[AttributeValueIn] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _sem_repetidos(self) -> "AttributeValuesAdd":
        _check_unique([v.value for v in self.values])
        return self


class AttributeValueUpdate(BaseModel):
    value: Name40 | None = None
    swatch: Swatch | None = Field(
        default=None, description="Envie null para tirar a amostra; omita para manter."
    )

    @field_validator("value")
    @classmethod
    def _norm(cls, v: str | None) -> str | None:
        return None if v is None else _strip(v)


class AttributeOut(BaseModel):
    id: UUID
    name: str
    values: list[AttributeValueOut] = Field(description="Na ordem da grade.")


def _check_unique(values: list[str]) -> None:
    seen = {v.casefold() for v in values}
    if len(seen) != len(values):
        raise ValueError("valores repetidos")


# ---------- categorias e modelos de segmento ----------


class CategoryIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=60)]

    _norm = field_validator("name")(_strip)


class CategoryOut(BaseModel):
    id: UUID
    name: str


class SegmentTemplateAttributeOut(BaseModel):
    name: str
    values: list[str]


class SegmentTemplateOut(BaseModel):
    code: str
    name: str
    description: str
    attributes: list[SegmentTemplateAttributeOut]
    categories: list[str]


class SegmentApplyOut(BaseModel):
    attributes: list[AttributeOut] = Field(description="Atributos da empresa após aplicar.")
    categories: list[CategoryOut] = Field(description="Categorias da empresa após aplicar.")


# ---------- produtos e variantes ----------


class GradeSelection(BaseModel):
    attribute_id: UUID
    value_ids: list[UUID] = Field(min_length=1, max_length=100)


class ProductCreate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    description: Annotated[str, Field(max_length=2000)] | None = None
    category_id: UUID | None = None
    unit: Unit = "un"
    grade: list[GradeSelection] = Field(
        default_factory=list,
        max_length=MAX_ATTRIBUTES_PER_PRODUCT,
        description=(
            "Atributos e valores da grade. Gera uma variante por combinação "
            f"(até {MAX_VARIANTS_PER_PRODUCT}). Vazio: uma variante única, sem atributos."
        ),
    )
    price: Money = Field(description="Preço de venda inicial de todas as variantes.")
    cost: Money | None = Field(default=None, description="Custo inicial de todas as variantes.")

    _norm = field_validator("name")(_strip)


class ProductUpdate(BaseModel):
    """Só os campos enviados mudam. `category_id: null` tira a categoria."""

    name: Annotated[str, Field(min_length=2, max_length=120)] | None = None
    description: Annotated[str, Field(max_length=2000)] | None = None
    category_id: UUID | None = None
    unit: Unit | None = None
    status: Status | None = None


class VariantsAdd(BaseModel):
    grade: list[GradeSelection] = Field(
        min_length=1,
        max_length=MAX_ATTRIBUTES_PER_PRODUCT,
        description="Os MESMOS atributos do produto; combinações que já existem são ignoradas.",
    )
    price: Money
    cost: Money | None = None


class VariantUpdate(BaseModel):
    """Só os campos enviados mudam. `barcode: null` tira o código de barras."""

    sku: (
        Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._/-]+$")] | None
    ) = None
    barcode: str | None = Field(default=None, description="EAN-8, EAN-13 ou GTIN-14 válido.")
    price: Money | None = None
    cost: Money | None = None
    status: Status | None = None

    @field_validator("barcode")
    @classmethod
    def _gtin(cls, v: str | None) -> str | None:
        if v is not None and not gtin_valido(v):
            raise ValueError("código de barras inválido (EAN-8, EAN-13 ou GTIN-14)")
        return v


class VariantOption(BaseModel):
    attribute_id: UUID
    attribute: str
    value_id: UUID
    value: str
    swatch: str | None


class VariantOut(BaseModel):
    id: UUID
    sku: str
    barcode: str | None
    internal_code: str = Field(
        description=(
            "Código interno da variante (CAT-002): EAN-13 começando com 20 (faixa de uso interno "
            "do GS1), gerado pela empresa em sequência. Nunca muda nem é reaproveitado; serve "
            "para etiquetar peça sem código de barras próprio."
        ),
        examples=["2000000000015"],
    )
    options: list[VariantOption] = Field(description="Na ordem dos atributos do produto.")
    price: Money
    cost: Money | None = Field(description="null quando o usuário não tem `custos.ver`.")
    status: Status


class CodeLookupOut(BaseModel):
    """Resultado da leitura de um código (câmera, leitor ou digitação)."""

    product_id: UUID
    product_code: int
    product_name: str
    unit: Unit
    matched: Literal["barcode", "internal_code"] = Field(
        description="Qual código bateu: o de barras do fabricante ou o interno."
    )
    variant: VariantOut


class ProductAttributeOut(BaseModel):
    id: UUID
    name: str


class ProductOut(BaseModel):
    id: UUID
    code: int = Field(description="Número sequencial do produto na empresa.")
    name: str
    description: str | None
    category: CategoryOut | None
    unit: Unit
    status: Status
    attributes: list[ProductAttributeOut]
    variants: list[VariantOut]
    created_at: datetime
    updated_at: datetime


class ProductSummary(BaseModel):
    id: UUID
    code: int
    name: str
    category: CategoryOut | None
    status: Status
    variant_count: int
    price_min: Money
    price_max: Money


class ProductPage(BaseModel):
    items: list[ProductSummary]
    next_cursor: str | None = Field(description="Envie em `cursor` para a próxima página.")
