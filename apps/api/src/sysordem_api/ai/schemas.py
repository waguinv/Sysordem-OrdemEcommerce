"""Formatos do cadastro de produto por foto (AI-001, ADR-0041).

A IA só **sugere**: nada entra no catálogo sem a pessoa revisar e salvar pelo `POST /products`.
Preço e custo nunca vêm da IA (ADR-0008: IA não define preço, saldo nem dado fiscal).
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from sysordem_api.catalog.schemas import Unit

MAX_PHOTO_BYTES = 5 * 1024 * 1024
ACCEPTED_TYPES = ("image/png", "image/jpeg", "image/webp")
AiKind = Literal["foto_produto"]


class AttributeSuggestion(BaseModel):
    name: Annotated[str, Field(max_length=40)] = Field(description='Ex.: "Cor", "Tamanho".')
    attribute_id: str | None = Field(
        default=None,
        description="Atributo da empresa com o mesmo nome (sem diferença de maiúsculas e "
        "acentos), se existir. null: a pessoa decide se cria o atributo.",
    )
    values: list[Annotated[str, Field(max_length=40)]] = Field(
        max_length=20, description="Valores vistos ou prováveis na foto (ex.: Azul)."
    )


class ProductDraftOut(BaseModel):
    """Rascunho para preencher a tela de novo produto. Nada foi gravado."""

    name: Annotated[str, Field(max_length=120)]
    description: Annotated[str, Field(max_length=2000)]
    category: Annotated[str, Field(max_length=60)] | None = Field(
        default=None, description="Categoria sugerida, em texto."
    )
    category_id: str | None = Field(
        default=None, description="Categoria da empresa com o mesmo nome, se existir."
    )
    unit: Unit = "un"
    attributes: list[AttributeSuggestion] = Field(default_factory=list, max_length=3)
    notes: list[Annotated[str, Field(max_length=200)]] = Field(
        default_factory=list,
        max_length=5,
        description='Avisos para a revisão (ex.: "marca não identificada"). Mostrar na tela.',
    )
    usage: "AiUsageOut"


class AiUsageOut(BaseModel):
    kind: AiKind = "foto_produto"
    used: int = Field(ge=0, description="Fotos analisadas neste mês (America/Sao_Paulo).")
    max: int | None = Field(default=None, description="Limite do plano no mês; null = sem limite.")
    available: bool = Field(
        description="false: a IA está pausada (sem configuração ou teto da plataforma no mês). "
        'Esconder o botão "Cadastrar por foto".'
    )


ProductDraftOut.model_rebuild()
