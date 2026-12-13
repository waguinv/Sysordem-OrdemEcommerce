"""Formatos da marca por empresa (contrato público, ADR-0025, spec 20).

A marca muda cores, logo, ícone, fonte (lista fechada) e cantos; nunca o layout, os fluxos ou as
cores de status. O backend calcula os tokens e corrige sozinho a cor que não tiver contraste
suficiente (WCAG 2.2 AA): nenhuma loja publica uma marca ilegível.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

HexColor = Annotated[
    str,
    Field(pattern=r"^#[0-9a-fA-F]{6}$", examples=["#1f6feb"]),
    AfterValidator(str.lower),
]
Radius = Literal["reto", "suave", "arredondado"]
FontFamily = Literal["inter", "roboto", "nunito", "montserrat", "lora"]
AssetKind = Literal["logo_light", "logo_dark", "logo_mono", "icon_square"]
ImageType = Literal["image/png", "image/jpeg", "image/webp"]
TokenName = Literal["primary", "secondary", "link", "focus", "text"]


class BrandSettings(BaseModel):
    """O que o lojista escolhe. Usado no rascunho e guardado em cada versão publicada."""

    display_name: str = Field(
        min_length=1,
        max_length=60,
        description="Nome que aparece na loja, no app instalado, no recibo e nas mensagens.",
    )
    slogan: str | None = Field(default=None, max_length=120)
    color_primary: HexColor = Field(description="Cor principal (botões, destaques).")
    color_secondary: HexColor = Field(description="Cor de apoio (selos, detalhes).")
    color_background: HexColor = Field(
        default="#ffffff", description="Fundo das páginas. Branco por padrão."
    )
    font_family: FontFamily = Field(
        default="inter", description="Lista fechada de fontes livres, hospedadas por nós."
    )
    radius: Radius = Field(default="suave", description="Cantos: reto, suave ou arredondado.")
    logo_light_id: UUID | None = Field(
        default=None, description="Imagem `logo_light` (logo para fundo claro)."
    )
    logo_dark_id: UUID | None = Field(
        default=None, description="Imagem `logo_dark` (logo para fundo escuro)."
    )
    logo_mono_id: UUID | None = Field(
        default=None, description="Imagem `logo_mono` (preto e branco, impressora térmica)."
    )
    icon_square_id: UUID | None = Field(
        default=None,
        description="Imagem `icon_square` (quadrada, mín. 512x512: ícone do app e favicon).",
    )


class Adjustment(BaseModel):
    """Cor trocada automaticamente por falta de contraste (o lojista é avisado)."""

    token: TokenName
    chosen: str = Field(description="Cor escolhida pelo lojista.")
    used: str = Field(description="Cor usada no lugar, com contraste suficiente.")
    against: str = Field(description="Cor de fundo contra a qual o contraste foi medido.")
    ratio_chosen: float = Field(description="Contraste da cor escolhida (ex.: 1.9 = 1,9:1).")
    ratio_used: float = Field(description="Contraste da cor usada.")
    minimum: float = Field(description="Mínimo exigido: 4,5 para texto e links, 3 para foco.")


class BrandTokens(BaseModel):
    """Tokens prontos para o frontend (CSS custom properties).

    As cores de status (`success`, `warning`, `error`, `sold_out`) são fixas: nunca mudam
    com a marca, para que "erro" não se confunda com a cor da loja."""

    version: int | None = Field(description="Versão publicada; `null` = tema padrão.")
    display_name: str
    slogan: str | None
    primary: str
    on_primary: str = Field(description="Texto sobre a cor principal (branco ou preto).")
    primary_hover: str
    primary_soft: str = Field(description="Tom bem claro da principal, para fundos de destaque.")
    secondary: str
    on_secondary: str
    background: str
    surface: str = Field(description="Fundo de cartões e campos.")
    text: str
    text_muted: str
    link: str = Field(description="Links e texto na cor da marca (contraste ≥ 4,5 no fundo).")
    focus: str = Field(description="Anel de foco (contraste ≥ 3 no fundo).")
    success: str
    warning: str
    error: str
    sold_out: str
    font_family: FontFamily
    radius: Radius
    radius_px: int
    logo_light_url: str | None
    logo_dark_url: str | None
    logo_mono_url: str | None
    icon_square_url: str | None


class BrandVersionOut(BaseModel):
    version: int
    settings: BrandSettings
    tokens: BrandTokens
    adjustments: list[Adjustment]
    restored_from: int | None = Field(description="Versão de origem, quando foi uma restauração.")
    published_at: datetime
    published_by: UUID | None


class BrandVersionSummary(BaseModel):
    version: int
    display_name: str
    color_primary: str
    restored_from: int | None
    published_at: datetime
    published_by: UUID | None


class BrandOut(BaseModel):
    """Tela de marca: rascunho em edição (com prévia dos tokens) e a versão no ar."""

    draft: BrandSettings
    draft_tokens: BrandTokens = Field(description="Prévia do rascunho (o que será publicado).")
    adjustments: list[Adjustment] = Field(description="Cores do rascunho que serão corrigidas.")
    published: BrandVersionOut | None
    has_unpublished_changes: bool
    updated_at: datetime | None
    updated_by: UUID | None


class Palette(BaseModel):
    """Combinação sugerida a partir das cores do logo ("pegar cores do meu logo")."""

    name: str
    color_primary: str
    color_secondary: str
    color_background: str


class BrandAssetOut(BaseModel):
    id: UUID
    kind: AssetKind
    content_type: ImageType
    width: int
    height: int
    size_bytes: int
    url: str = Field(description="Endereço da imagem na API (exige sessão da empresa).")
    suggested_palettes: list[Palette] = Field(
        description="Até 3 combinações tiradas do logo; vazia para o ícone e o logo P&B."
    )
    created_at: datetime
