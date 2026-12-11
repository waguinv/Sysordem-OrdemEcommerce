"""Rotas do catálogo (CAT-001, ADR-0018). Contrato publicado; respondem 501 até a parte 2.

Permissões: `catalogo.ver` para ler, `catalogo.editar` para alterar, `custos.ver` para ver custo.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.catalog.schemas import (
    AttributeCreate,
    AttributeOut,
    AttributeUpdate,
    AttributeValuesAdd,
    AttributeValueUpdate,
    CategoryIn,
    CategoryOut,
    ProductCreate,
    ProductOut,
    ProductPage,
    ProductUpdate,
    SegmentApplyOut,
    SegmentTemplateOut,
    Status,
    VariantOut,
    VariantsAdd,
    VariantUpdate,
)
from sysordem_api.errors import AppError, error_responses

router = APIRouter(tags=["catalogo"])

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")
_CSRF = [Depends(require_csrf_header)]
_LER = error_responses(401, 403, 409)
_EDITAR = error_responses(401, 403, 404, 409, 422)


# ---------- atributos ----------


@router.get(
    "/catalog/attributes",
    response_model=list[AttributeOut],
    responses=_LER,
    summary="Atributos de grade da empresa (Tamanho, Cor...)",
    description="Exige `catalogo.ver`. Ordenados por nome; valores na ordem da grade.",
)
async def listar_atributos() -> list[AttributeOut]:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/catalog/attributes",
    response_model=AttributeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Criar atributo com seus valores",
    description="Exige `catalogo.editar`. 409 `atributo_ja_existe` (nome igual, sem diferenciar "
    "maiúsculas).",
)
async def criar_atributo(body: AttributeCreate) -> AttributeOut:
    raise _NAO_IMPLEMENTADO


@router.patch(
    "/catalog/attributes/{attribute_id}",
    response_model=AttributeOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Renomear atributo",
    description="Exige `catalogo.editar`. 404 `atributo_nao_encontrado`; 409 `atributo_ja_existe`.",
)
async def renomear_atributo(attribute_id: UUID, body: AttributeUpdate) -> AttributeOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/catalog/attributes/{attribute_id}/values",
    response_model=AttributeOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Acrescentar valores ao fim da grade do atributo",
    description="Exige `catalogo.editar`. 409 `valor_ja_existe`.",
)
async def acrescentar_valores(attribute_id: UUID, body: AttributeValuesAdd) -> AttributeOut:
    raise _NAO_IMPLEMENTADO


@router.patch(
    "/catalog/attributes/{attribute_id}/values/{value_id}",
    response_model=AttributeOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Renomear valor ou trocar a cor de amostra",
    description="Exige `catalogo.editar`. 404 `valor_nao_encontrado`; 409 `valor_ja_existe`.",
)
async def alterar_valor(
    attribute_id: UUID, value_id: UUID, body: AttributeValueUpdate
) -> AttributeOut:
    raise _NAO_IMPLEMENTADO


@router.delete(
    "/catalog/attributes/{attribute_id}/values/{value_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409),
    summary="Apagar valor que nenhuma variante usa",
    description="Exige `catalogo.editar`. 409 `valor_em_uso` se alguma variante usa o valor.",
)
async def apagar_valor(attribute_id: UUID, value_id: UUID) -> Response:
    raise _NAO_IMPLEMENTADO


# ---------- categorias ----------


@router.get(
    "/catalog/categories",
    response_model=list[CategoryOut],
    responses=_LER,
    summary="Categorias da empresa",
    description="Exige `catalogo.ver`. Ordenadas por nome.",
)
async def listar_categorias() -> list[CategoryOut]:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/catalog/categories",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Criar categoria",
    description="Exige `catalogo.editar`. 409 `categoria_ja_existe`.",
)
async def criar_categoria(body: CategoryIn) -> CategoryOut:
    raise _NAO_IMPLEMENTADO


@router.patch(
    "/catalog/categories/{category_id}",
    response_model=CategoryOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Renomear categoria",
    description=(
        "Exige `catalogo.editar`. 404 `categoria_nao_encontrada`; 409 `categoria_ja_existe`."
    ),
)
async def renomear_categoria(category_id: UUID, body: CategoryIn) -> CategoryOut:
    raise _NAO_IMPLEMENTADO


# ---------- modelos de segmento ----------


@router.get(
    "/catalog/segment-templates",
    response_model=list[SegmentTemplateOut],
    responses=_LER,
    summary="Modelos de segmento disponíveis (Vestuário...)",
    description="Exige `catalogo.ver`.",
)
async def listar_modelos() -> list[SegmentTemplateOut]:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/catalog/segment-templates/{code}/apply",
    response_model=SegmentApplyOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409),
    summary="Aplicar modelo de segmento na empresa",
    description=(
        "Exige `catalogo.editar`. Copia atributos, valores e categorias do modelo. Pode ser "
        "chamado de novo: só acrescenta o que falta (nomes comparados sem diferenciar "
        "maiúsculas). 404 `modelo_nao_encontrado`."
    ),
)
async def aplicar_modelo(code: str) -> SegmentApplyOut:
    raise _NAO_IMPLEMENTADO


# ---------- produtos ----------


@router.get(
    "/products",
    response_model=ProductPage,
    responses=error_responses(401, 403, 409, 422),
    summary="Listar produtos (paginado por cursor)",
    description=(
        "Exige `catalogo.ver`. Ordenados por nome. `q` busca no nome, no SKU e no código de "
        "barras. 422 `cursor_invalido`."
    ),
)
async def listar_produtos(
    q: Annotated[str | None, Query(max_length=80)] = None,
    category_id: UUID | None = None,
    status_: Annotated[Status | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> ProductPage:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/products",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Criar produto com grade",
    description=(
        "Exige `catalogo.editar`. Gera uma variante por combinação da grade, com SKU "
        "automático (`<código>-<valor>-<valor>`). 404 `categoria_nao_encontrada`; 422 "
        "`grade_invalida` (atributo repetido ou valor que não é do atributo) e "
        "`grade_grande_demais` (mais de 200 combinações)."
    ),
)
async def criar_produto(body: ProductCreate) -> ProductOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/products/{product_id}",
    response_model=ProductOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Produto com todas as variantes",
    description="Exige `catalogo.ver`. 404 `produto_nao_encontrado`.",
)
async def ver_produto(product_id: UUID) -> ProductOut:
    raise _NAO_IMPLEMENTADO


@router.patch(
    "/products/{product_id}",
    response_model=ProductOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Alterar dados do produto",
    description=(
        "Exige `catalogo.editar`. `status: inativo` tira o produto de venda (nada é apagado). "
        "404 `produto_nao_encontrado` ou `categoria_nao_encontrada`."
    ),
)
async def alterar_produto(product_id: UUID, body: ProductUpdate) -> ProductOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/products/{product_id}/variants",
    response_model=ProductOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Acrescentar combinações à grade (ex.: um tamanho novo)",
    description=(
        "Exige `catalogo.editar`. A grade enviada precisa usar exatamente os atributos do "
        "produto (senão 422 `grade_invalida`). Combinações existentes são ignoradas."
    ),
)
async def acrescentar_variantes(product_id: UUID, body: VariantsAdd) -> ProductOut:
    raise _NAO_IMPLEMENTADO


@router.patch(
    "/products/{product_id}/variants/{variant_id}",
    response_model=VariantOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Alterar SKU, código de barras, preço, custo ou situação de uma variante",
    description=(
        "Exige `catalogo.editar`. 404 `variante_nao_encontrada`; 409 `sku_em_uso` ou "
        "`codigo_barras_em_uso` (únicos na empresa)."
    ),
)
async def alterar_variante(product_id: UUID, variant_id: UUID, body: VariantUpdate) -> VariantOut:
    raise _NAO_IMPLEMENTADO
