"""Rotas do catálogo (CAT-001, ADR-0018).

Permissões: `catalogo.ver` para ler, `catalogo.editar` para alterar, `custos.ver` para ver custo.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.catalog import service
from sysordem_api.catalog.schemas import (
    AttributeCreate,
    AttributeOut,
    AttributeUpdate,
    AttributeValuesAdd,
    AttributeValueUpdate,
    CategoryIn,
    CategoryOut,
    CodeLookupOut,
    GradeSelection,
    ProductCreate,
    ProductOut,
    ProductPage,
    ProductUpdate,
    SegmentApplyOut,
    SegmentTemplateAttributeOut,
    SegmentTemplateOut,
    Status,
    VariantOut,
    VariantsAdd,
    VariantUpdate,
)
from sysordem_api.catalog.templates import TEMPLATES
from sysordem_api.errors import AppError, error_responses
from sysordem_api.plans import service as plans
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["catalogo"])

Ver = Annotated[TenantContext, Depends(require_permission(Permission.CATALOGO_VER))]
Editar = Annotated[TenantContext, Depends(require_permission(Permission.CATALOGO_EDITAR))]

_ERRORS = {
    "atributo_nao_encontrado": (404, "Atributo não encontrado."),
    "valor_nao_encontrado": (404, "Valor não encontrado."),
    "categoria_nao_encontrada": (404, "Categoria não encontrada."),
    "produto_nao_encontrado": (404, "Produto não encontrado."),
    "variante_nao_encontrada": (404, "Variante não encontrada."),
    "codigo_nao_encontrado": (404, "Nenhum item com esse código."),
    "modelo_nao_encontrado": (404, "Modelo de segmento não encontrado."),
    "atributo_ja_existe": (409, "Já existe um atributo com esse nome."),
    "valor_ja_existe": (409, "Esse valor já existe no atributo."),
    "categoria_ja_existe": (409, "Já existe uma categoria com esse nome."),
    "valor_em_uso": (409, "Esse valor é usado por produtos e não pode ser apagado."),
    "sku_em_uso": (409, "Esse SKU já é usado por outro item."),
    "codigo_barras_em_uso": (409, "Esse código de barras já é usado por outro item."),
    "grade_invalida": (422, "A grade tem atributo ou valor inválido."),
    "grade_grande_demais": (422, "A grade passa de 200 combinações."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
}


def _erro(e: service.CatalogError) -> AppError:
    status_code, message = _ERRORS[e.code]
    return AppError(status_code, e.code, message)


def _show_cost(ctx: TenantContext) -> bool:
    return Permission.CUSTOS_VER in ctx.permissions


def _grade(items: list[GradeSelection]) -> list[tuple[UUID, list[UUID]]]:
    return [(g.attribute_id, list(g.value_ids)) for g in items]


_CSRF = [Depends(require_csrf_header)]
_LER = error_responses(401, 403, 409)
_EDITAR = error_responses(401, 403, 404, 409, 422)
_EDITAR_PLANO = error_responses(401, 402, 403, 404, 409, 422)  # ADR-0040


# ---------- atributos ----------


@router.get(
    "/catalog/attributes",
    response_model=list[AttributeOut],
    responses=_LER,
    summary="Atributos de grade da empresa (Tamanho, Cor...)",
    description="Exige `catalogo.ver`. Ordenados por nome; valores na ordem da grade.",
)
async def listar_atributos(ctx: Ver, db: DbDep) -> list[AttributeOut]:
    return await service.list_attributes(db, ctx.tenant_id)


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
async def criar_atributo(body: AttributeCreate, ctx: Editar, db: DbDep) -> AttributeOut:
    values = [(v.value, v.swatch) for v in body.values]
    try:
        return await service.create_attribute(db, ctx.tenant_id, body.name, values)
    except service.CatalogError as e:
        raise _erro(e) from None


@router.patch(
    "/catalog/attributes/{attribute_id}",
    response_model=AttributeOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Renomear atributo",
    description="Exige `catalogo.editar`. 404 `atributo_nao_encontrado`; 409 `atributo_ja_existe`.",
)
async def renomear_atributo(
    attribute_id: UUID, body: AttributeUpdate, ctx: Editar, db: DbDep
) -> AttributeOut:
    try:
        return await service.rename_attribute(db, ctx.tenant_id, attribute_id, body.name)
    except service.CatalogError as e:
        raise _erro(e) from None


@router.post(
    "/catalog/attributes/{attribute_id}/values",
    response_model=AttributeOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Acrescentar valores ao fim da grade do atributo",
    description="Exige `catalogo.editar`. 409 `valor_ja_existe`.",
)
async def acrescentar_valores(
    attribute_id: UUID, body: AttributeValuesAdd, ctx: Editar, db: DbDep
) -> AttributeOut:
    values = [(v.value, v.swatch) for v in body.values]
    try:
        return await service.add_values(db, ctx.tenant_id, attribute_id, values)
    except service.CatalogError as e:
        raise _erro(e) from None


@router.patch(
    "/catalog/attributes/{attribute_id}/values/{value_id}",
    response_model=AttributeOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Renomear valor ou trocar a cor de amostra",
    description="Exige `catalogo.editar`. 404 `valor_nao_encontrado`; 409 `valor_ja_existe`.",
)
async def alterar_valor(
    attribute_id: UUID, value_id: UUID, body: AttributeValueUpdate, ctx: Editar, db: DbDep
) -> AttributeOut:
    changes = body.model_dump(exclude_unset=True)
    try:
        return await service.update_value(db, ctx.tenant_id, attribute_id, value_id, changes)
    except service.CatalogError as e:
        raise _erro(e) from None


@router.delete(
    "/catalog/attributes/{attribute_id}/values/{value_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409),
    summary="Apagar valor que nenhuma variante usa",
    description="Exige `catalogo.editar`. 409 `valor_em_uso` se alguma variante usa o valor.",
)
async def apagar_valor(attribute_id: UUID, value_id: UUID, ctx: Editar, db: DbDep) -> Response:
    try:
        await service.delete_value(db, ctx.tenant_id, attribute_id, value_id)
    except service.CatalogError as e:
        raise _erro(e) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- categorias ----------


@router.get(
    "/catalog/categories",
    response_model=list[CategoryOut],
    responses=_LER,
    summary="Categorias da empresa",
    description="Exige `catalogo.ver`. Ordenadas por nome.",
)
async def listar_categorias(ctx: Ver, db: DbDep) -> list[CategoryOut]:
    return await service.list_categories(db, ctx.tenant_id)


@router.post(
    "/catalog/categories",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Criar categoria",
    description="Exige `catalogo.editar`. 409 `categoria_ja_existe`.",
)
async def criar_categoria(body: CategoryIn, ctx: Editar, db: DbDep) -> CategoryOut:
    try:
        return await service.create_category(db, ctx.tenant_id, body.name)
    except service.CatalogError as e:
        raise _erro(e) from None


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
async def renomear_categoria(
    category_id: UUID, body: CategoryIn, ctx: Editar, db: DbDep
) -> CategoryOut:
    try:
        return await service.rename_category(db, ctx.tenant_id, category_id, body.name)
    except service.CatalogError as e:
        raise _erro(e) from None


# ---------- modelos de segmento ----------


@router.get(
    "/catalog/segment-templates",
    response_model=list[SegmentTemplateOut],
    responses=_LER,
    summary="Modelos de segmento disponíveis (Vestuário...)",
    description="Exige `catalogo.ver`.",
)
async def listar_modelos(ctx: Ver) -> list[SegmentTemplateOut]:
    return [
        SegmentTemplateOut(
            code=t.code,
            name=t.name,
            description=t.description,
            attributes=[
                SegmentTemplateAttributeOut(name=a.name, values=[v.value for v in a.values])
                for a in t.attributes
            ],
            categories=list(t.categories),
        )
        for t in TEMPLATES.values()
    ]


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
async def aplicar_modelo(code: str, ctx: Editar, db: DbDep) -> SegmentApplyOut:
    try:
        return await service.apply_template(db, ctx.tenant_id, code)
    except service.CatalogError as e:
        raise _erro(e) from None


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
    ctx: Ver,
    db: DbDep,
    q: Annotated[str | None, Query(max_length=80)] = None,
    category_id: UUID | None = None,
    status_: Annotated[Status | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> ProductPage:
    try:
        return await service.list_products(
            db,
            ctx.tenant_id,
            q=q,
            category_id=category_id,
            status=status_,
            limit=limit,
            cursor=cursor,
        )
    except service.CatalogError as e:
        raise _erro(e) from None


@router.post(
    "/products",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=_EDITAR_PLANO,
    summary="Criar produto com grade",
    description=(
        "Exige `catalogo.editar`. Gera uma variante por combinação da grade, com SKU "
        "automático (`<código>-<valor>-<valor>`). 404 `categoria_nao_encontrada`; 422 "
        "`grade_invalida` (atributo repetido ou valor que não é do atributo) e "
        "`grade_grande_demais` (mais de 200 combinações). 402 `assinatura_bloqueada` ou "
        "`limite_do_plano` (ADR-0040)."
    ),
)
async def criar_produto(body: ProductCreate, ctx: Editar, db: DbDep) -> ProductOut:
    await plans.check(db, ctx.tenant, operational=True, slot="produtos")
    try:
        return await service.create_product(
            db,
            ctx.tenant_id,
            ctx.actor,
            name=body.name,
            description=body.description,
            category_id=body.category_id,
            unit=body.unit,
            grade=_grade(body.grade),
            price=body.price,
            cost=body.cost,
            show_cost=_show_cost(ctx),
        )
    except service.CatalogError as e:
        raise _erro(e) from None


@router.get(
    "/products/{product_id}",
    response_model=ProductOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Produto com todas as variantes",
    description="Exige `catalogo.ver`. 404 `produto_nao_encontrado`.",
)
async def ver_produto(product_id: UUID, ctx: Ver, db: DbDep) -> ProductOut:
    try:
        return await service.get_product(db, ctx.tenant_id, product_id, show_cost=_show_cost(ctx))
    except service.CatalogError as e:
        raise _erro(e) from None


@router.patch(
    "/products/{product_id}",
    response_model=ProductOut,
    dependencies=_CSRF,
    responses=_EDITAR_PLANO,
    summary="Alterar dados do produto",
    description=(
        "Exige `catalogo.editar`. `status: inativo` tira o produto de venda (nada é apagado). "
        "404 `produto_nao_encontrado` ou `categoria_nao_encontrada`. Reativar acima do limite "
        "do plano: 402 `limite_do_plano`."
    ),
)
async def alterar_produto(
    product_id: UUID, body: ProductUpdate, ctx: Editar, db: DbDep
) -> ProductOut:
    if body.status == "ativo" and await service.product_status(db, product_id) == "inativo":
        await plans.check(db, ctx.tenant, slot="produtos")  # reativar aumenta o uso
    try:
        return await service.update_product(
            db,
            ctx.tenant_id,
            ctx.actor,
            product_id,
            body.model_dump(exclude_unset=True),
            show_cost=_show_cost(ctx),
        )
    except service.CatalogError as e:
        raise _erro(e) from None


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
async def acrescentar_variantes(
    product_id: UUID, body: VariantsAdd, ctx: Editar, db: DbDep
) -> ProductOut:
    try:
        return await service.add_variants(
            db,
            ctx.tenant_id,
            ctx.actor,
            product_id,
            _grade(body.grade),
            body.price,
            body.cost,
            show_cost=_show_cost(ctx),
        )
    except service.CatalogError as e:
        raise _erro(e) from None


@router.patch(
    "/products/{product_id}/variants/{variant_id}",
    response_model=VariantOut,
    dependencies=_CSRF,
    responses=_EDITAR,
    summary="Alterar SKU, código de barras, preço, custo ou situação de uma variante",
    description=(
        "Exige `catalogo.editar`. 404 `variante_nao_encontrada`; 409 `sku_em_uso` ou "
        "`codigo_barras_em_uso` (únicos na empresa; o código de barras também não pode repetir "
        "o código interno de outra variante). O código interno não muda por esta rota."
    ),
)
async def alterar_variante(
    product_id: UUID, variant_id: UUID, body: VariantUpdate, ctx: Editar, db: DbDep
) -> VariantOut:
    try:
        return await service.update_variant(
            db,
            ctx.tenant_id,
            ctx.actor,
            product_id,
            variant_id,
            body.model_dump(exclude_unset=True),
            show_cost=_show_cost(ctx),
        )
    except service.CatalogError as e:
        raise _erro(e) from None


@router.get(
    "/catalog/codes/{code}",
    response_model=CodeLookupOut,
    responses=error_responses(401, 403, 404, 422),
    summary="Achar a variante pelo código lido (código de barras ou código interno)",
    description=(
        "Exige `catalogo.ver`. Para leitor, câmera ou digitação no PDV e na expedição. Procura no "
        "código de barras do fabricante e no código interno (CAT-002), que nunca se repetem na "
        "empresa. Acha também variantes e produtos inativos: quem chama decide se pode vender. "
        "404 `codigo_nao_encontrado`."
    ),
)
async def achar_por_codigo(
    code: Annotated[str, Path(pattern=r"^[0-9]{8,14}$", description="Só dígitos, 8 a 14.")],
    ctx: Ver,
    db: DbDep,
) -> CodeLookupOut:
    try:
        return await service.find_by_code(db, ctx.tenant_id, code, show_cost=_show_cost(ctx))
    except service.CatalogError as e:
        raise _erro(e) from None
