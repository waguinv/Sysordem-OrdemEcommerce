"""Rotas de preços (PRI-001, ADR-0020).

Permissões: `catalogo.ver` para ler listas e calcular preço; `catalogo.editar` para criar e
alterar listas e seus preços; `custos.ver` para ver o custo ao lado do preço.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.plans import service as plans
from sysordem_api.pricing import service
from sysordem_api.pricing.schemas import (
    PriceListCreate,
    PriceListItemPage,
    PriceListItemsResult,
    PriceListItemsSet,
    PriceListOut,
    PriceListUpdate,
    QuoteIn,
    QuoteOut,
)
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["precos"])

Ver = Annotated[TenantContext, Depends(require_permission(Permission.CATALOGO_VER))]
Editar = Annotated[TenantContext, Depends(require_permission(Permission.CATALOGO_EDITAR))]

_ERRORS = {
    "lista_nao_encontrada": (404, "Lista de preço não encontrada."),
    "variante_nao_encontrada": (404, "Item não encontrado no catálogo."),
    "cliente_nao_encontrado": (404, "Cliente não encontrado."),
    "lista_ja_existe": (409, "Já existe uma lista com esse nome."),
    "variante_inativa": (409, "Esse item está fora de venda."),
    "campo_so_no_atacado": (422, "O mínimo de peças só existe na lista de atacado."),
    "quantidade_fracionada": (422, "Esse item é contado em peças: use número inteiro."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
}


def _erro(e: service.PricingError) -> AppError:
    status_code, message = _ERRORS[e.code]
    return AppError(status_code, e.code, message, e.details)


_CSRF = [Depends(require_csrf_header)]


@router.get(
    "/price-lists",
    response_model=list[PriceListOut],
    responses=error_responses(401, 403, 409),
    summary="Listas de preço da empresa",
    description=(
        "Exige `catalogo.ver`. A lista `atacado` vem primeiro (é criada na primeira consulta, "
        "inativa e com mínimo de 6 peças); depois as personalizadas, por nome."
    ),
)
async def listar_listas(ctx: Ver, db: DbDep) -> list[PriceListOut]:
    return await service.list_price_lists(db, ctx.tenant_id)


@router.post(
    "/price-lists",
    response_model=PriceListOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 409, 422),
    summary="Criar lista de preço personalizada",
    description=(
        "Exige `catalogo.editar`. Nasce ativa e vazia. Nome repetido na empresa → 409 "
        "`lista_ja_existe`."
    ),
)
async def criar_lista(body: PriceListCreate, ctx: Editar, db: DbDep) -> PriceListOut:
    await plans.check(db, ctx.tenant, feature="atacado")
    try:
        return await service.create_price_list(db, ctx.tenant_id, ctx.actor, body.name)
    except service.PricingError as e:
        raise _erro(e) from None


@router.get(
    "/price-lists/{price_list_id}",
    response_model=PriceListOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Lista de preço",
    description="Exige `catalogo.ver`. 404 `lista_nao_encontrada`.",
)
async def ver_lista(price_list_id: UUID, ctx: Ver, db: DbDep) -> PriceListOut:
    try:
        return await service.get_price_list(db, ctx.tenant_id, price_list_id)
    except service.PricingError as e:
        raise _erro(e) from None


@router.patch(
    "/price-lists/{price_list_id}",
    response_model=PriceListOut,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Renomear, ligar/desligar ou mudar o mínimo do atacado",
    description=(
        "Exige `catalogo.editar`. Lista não se apaga: fica `inativa` (pedidos antigos guardam "
        "o preço que usaram). Desligar a lista `atacado` desliga o atacado da empresa. "
        "`min_quantity` só na lista `atacado`: 422 `campo_so_no_atacado`. 404 "
        "`lista_nao_encontrada`; 409 `lista_ja_existe`. Mudanças entram na auditoria."
    ),
)
async def alterar_lista(
    price_list_id: UUID, body: PriceListUpdate, ctx: Editar, db: DbDep
) -> PriceListOut:
    await plans.check(db, ctx.tenant, feature="atacado")
    try:
        return await service.update_price_list(db, ctx.tenant_id, ctx.actor, price_list_id, body)
    except service.PricingError as e:
        raise _erro(e) from None


@router.get(
    "/price-lists/{price_list_id}/items",
    response_model=PriceListItemPage,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Variantes do catálogo com o preço desta lista",
    description=(
        "Exige `catalogo.ver`. Uma linha por variante ativa do catálogo, com o preço de varejo "
        "e o desta lista (`null` se não tem), ordenada por nome do produto e ordem da grade. "
        "`only_priced` mostra só as que têm preço na lista. `cost` só com `custos.ver`. 404 "
        "`lista_nao_encontrada`; 422 `cursor_invalido`."
    ),
)
async def listar_precos(
    price_list_id: UUID,
    ctx: Ver,
    db: DbDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    product_id: UUID | None = None,
    only_priced: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
) -> PriceListItemPage:
    try:
        return await service.list_items(
            db,
            ctx.tenant_id,
            price_list_id,
            q=q,
            product_id=product_id,
            only_priced=only_priced,
            limit=limit,
            cursor=cursor,
            show_cost=Permission.CUSTOS_VER in ctx.permissions,
        )
    except service.PricingError as e:
        raise _erro(e) from None


@router.put(
    "/price-lists/{price_list_id}/items",
    response_model=PriceListItemsResult,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 404, 409, 422),
    summary="Gravar preços da lista (em lote)",
    description=(
        "Exige `catalogo.editar`. Até 500 variantes por chamada; `price: null` tira a variante "
        "da lista. Tudo ou nada: uma variante inexistente → 404 `variante_nao_encontrada` e "
        "nada é gravado. Variantes não enviadas ficam como estão. 404 `lista_nao_encontrada`. "
        "Mudanças entram na auditoria com o preço antes e depois."
    ),
)
async def gravar_precos(
    price_list_id: UUID, body: PriceListItemsSet, ctx: Editar, db: DbDep
) -> PriceListItemsResult:
    await plans.check(db, ctx.tenant, feature="atacado")
    try:
        return await service.set_items(db, ctx.tenant_id, ctx.actor, price_list_id, body)
    except service.PricingError as e:
        raise _erro(e) from None


@router.post(
    "/pricing/quote",
    response_model=QuoteOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Calcular o preço de um pedido",
    description=(
        "Exige `catalogo.ver`. O backend é a autoridade do preço: sacola, PDV e pedido usam "
        "este cálculo e nunca um preço vindo da tela. Não grava nada.\n\n"
        "Para cada item, na ordem:\n"
        "1. **lista**: `price_list_id` informado (ou a lista ativa do `customer_id`) e a "
        "variante tem preço nessa lista;\n"
        "2. **atacado**: lista `atacado` ativa, o pedido soma pelo menos `min_quantity` peças e "
        "a variante tem preço de atacado;\n"
        "3. **varejo**: o preço da variante no catálogo.\n\n"
        "Contam para o mínimo as quantidades de itens em unidades de peça (`un`, `par`, `cx`, "
        "`pct`); itens em kg, m, l etc. não contam, mas recebem o preço de atacado quando ele é "
        "atingido. 404 `variante_nao_encontrada`, `lista_nao_encontrada` ou "
        "`cliente_nao_encontrado`; 409 "
        "`variante_inativa`; 422 `quantidade_fracionada`."
    ),
)
async def calcular(body: QuoteIn, ctx: Ver, db: DbDep) -> QuoteOut:
    try:
        return await service.quote(db, ctx.tenant_id, body)
    except service.PricingError as e:
        raise _erro(e) from None
