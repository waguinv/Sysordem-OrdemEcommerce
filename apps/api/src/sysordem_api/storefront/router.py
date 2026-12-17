"""Loja pública: vitrine, produto, sacola e imagens da marca, sem login (WEB-001, ADR-0044).

A empresa vem do `slug` do endereço, achada no servidor; nunca de um id enviado pelo navegador.
Resposta 501 até a parte 2.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.storefront.schemas import (
    CartQuoteIn,
    CartQuoteOut,
    StoreOut,
    StoreProduct,
    StoreProductPage,
)

router = APIRouter(prefix="/storefront/{slug}", tags=["loja"])

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")
_CSRF = [Depends(require_csrf_header)]
_IMAGEM: dict[str, Any] = {
    "content": {
        t: {"schema": {"type": "string", "format": "binary"}}
        for t in ("image/png", "image/jpeg", "image/webp")
    }
}

Slug = Annotated[
    str,
    Path(
        min_length=3,
        max_length=40,
        pattern=r"^[a-z0-9][a-z0-9-]*[a-z0-9]$",
        description="Endereço da loja, ex.: atelie-da-ana.",
    ),
]
_LOJA_404 = "404 `loja_nao_encontrada` para endereço inexistente ou empresa suspensa."


@router.get(
    "",
    response_model=StoreOut,
    responses=error_responses(404, 422),
    summary="Dados da loja: nome, marca publicada e categorias",
    description=(
        f"Sem login. {_LOJA_404} Empresa com cobrança bloqueada continua no ar (ADR-0040). "
        "`Cache-Control: public, max-age=60`."
    ),
)
async def loja(slug: Slug, db: DbDep, response: Response) -> StoreOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/products",
    response_model=StoreProductPage,
    responses=error_responses(404, 422),
    summary="Vitrine: produtos à venda, com busca e categoria",
    description=(
        f"Sem login. Só produto `ativo` com variante `ativa`, em ordem alfabética. `q` procura "
        f"no nome e na descrição. Cursor adulterado: 422 `cursor_invalido`. {_LOJA_404}"
    ),
)
async def vitrine(
    slug: Slug,
    db: DbDep,
    response: Response,
    q: Annotated[str | None, Query(max_length=80, description="Busca por nome.")] = None,
    category_id: Annotated[UUID | None, Query(description="Só desta categoria.")] = None,
    limit: Annotated[int, Query(ge=1, le=48)] = 24,
    cursor: Annotated[str | None, Query(max_length=400)] = None,
) -> StoreProductPage:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/products/{code}",
    response_model=StoreProduct,
    responses=error_responses(404, 422),
    summary="Página do produto, com a grade e a disponibilidade de cada variante",
    description=(
        "Sem login. Produto inativo, sem variante ativa ou de outra loja: 404 "
        f"`produto_nao_encontrado`. {_LOJA_404}"
    ),
)
async def produto(
    slug: Slug,
    db: DbDep,
    response: Response,
    code: Annotated[int, Path(ge=1, le=2_147_483_647)],
) -> StoreProduct:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/cart/quote",
    response_model=CartQuoteOut,
    dependencies=_CSRF,
    responses=error_responses(403, 404, 422, 429, 503),
    summary="Conferir a sacola: preço, disponibilidade e subtotal",
    description=(
        "Sem login; exige o cabeçalho CSRF. Não grava nada nem reserva estoque. O preço vem do "
        "servidor (varejo, ou atacado quando a quantidade mínima é atingida). Cada linha volta "
        "`ok`, `ajustado` ou `indisponivel`. Limite por IP: 429 `tentativas_demais`; sem o "
        f"controle de tentativas, 503. {_LOJA_404}"
    ),
)
async def conferir_sacola(slug: Slug, body: CartQuoteIn, db: DbDep) -> CartQuoteOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/assets/{asset_id}",
    response_class=Response,
    responses={
        200: {"description": "A imagem.", **_IMAGEM},
        **error_responses(404, 422),
    },
    summary="Imagem da marca publicada (logo ou ícone)",
    description=(
        "Sem login. Só imagens usadas pela versão publicada da marca; rascunho, imagem antiga ou "
        f"de outra loja: 404 `imagem_nao_encontrada`. {_LOJA_404}"
    ),
)
async def imagem(slug: Slug, asset_id: UUID, db: DbDep) -> Response:
    raise _NAO_IMPLEMENTADO
