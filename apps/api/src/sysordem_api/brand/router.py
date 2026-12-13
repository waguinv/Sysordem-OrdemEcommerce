"""Rotas da marca por empresa (BRD-001, ADR-0025).

Permissões:
- `empresa.ver` (todos os papéis): tokens da marca publicada e as imagens dela;
- `marca.editar` (dono e administrador): rascunho, envio de imagens, publicar e restaurar.

Fluxo: editar o rascunho → ver a prévia (`draft_tokens`) → publicar. Cada publicação é uma
versão nova e imutável; restaurar publica de novo o conteúdo de uma versão anterior.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import Response

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.brand.schemas import (
    AssetKind,
    BrandAssetOut,
    BrandOut,
    BrandSettings,
    BrandTokens,
    BrandVersionOut,
    BrandVersionSummary,
)
from sysordem_api.errors import AppError, error_responses
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["marca"])

Ver = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_VER))]
Editar = Annotated[TenantContext, Depends(require_permission(Permission.MARCA_EDITAR))]

MAX_UPLOAD_BYTES = 2 * 1024 * 1024

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")
_CSRF = [Depends(require_csrf_header)]
_IMAGEM: dict[str, Any] = {
    "content": {
        t: {"schema": {"type": "string", "format": "binary"}}
        for t in ("image/png", "image/jpeg", "image/webp")
    }
}


@router.get(
    "/brand/tokens",
    response_model=BrandTokens,
    responses=error_responses(401, 403, 409),
    summary="Tokens da marca publicada",
    description=(
        "Exige `empresa.ver`. Sem marca publicada, devolve o tema padrão (`version: null`) com "
        "o nome da empresa."
    ),
)
async def tokens(ctx: Ver, db: DbDep) -> BrandTokens:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/brand",
    response_model=BrandOut,
    responses=error_responses(401, 403, 409),
    summary="Marca: rascunho, prévia e versão publicada",
    description=(
        "Exige `marca.editar`. Sem rascunho salvo, ele começa com o nome da empresa e as cores "
        "padrão. `adjustments` lista as cores que serão corrigidas por falta de contraste."
    ),
)
async def ver_marca(ctx: Editar, db: DbDep) -> BrandOut:
    raise _NAO_IMPLEMENTADO


@router.put(
    "/brand/draft",
    response_model=BrandOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Salvar o rascunho da marca",
    description=(
        "Exige `marca.editar`. Substitui o rascunho inteiro; não muda nada no ar. Cada imagem "
        "precisa ser da empresa e do tipo do campo (422 `imagem_invalida_para_campo`)."
    ),
)
async def salvar_rascunho(ctx: Editar, db: DbDep, body: BrandSettings) -> BrandOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/brand/assets",
    status_code=201,
    response_model=BrandAssetOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 413, 415, 422, 503),
    openapi_extra={"requestBody": {"required": True, **_IMAGEM}},
    summary="Enviar logo ou ícone",
    description=(
        "Exige `marca.editar`. O corpo é a própria imagem (`Content-Type` image/png, image/jpeg "
        "ou image/webp), até 2 MB. SVG não é aceito nesta versão. A imagem é aberta e gravada de "
        "novo no servidor (sem metadados, como localização da foto); o tipo vale pelo conteúdo, "
        "não pelo cabeçalho. Logos: 64 a 4096 px. Ícone: quadrado, de 512 a 4096 px. Erros: "
        "413 `arquivo_grande`, 415 `formato_nao_aceito`, 422 `imagem_invalida` e "
        "`dimensoes_invalidas`, 503 `armazenamento_indisponivel`. Para logos coloridos, sugere "
        "até 3 combinações de cores."
    ),
)
async def enviar_imagem(
    ctx: Editar,
    db: DbDep,
    request: Request,
    kind: Annotated[AssetKind, Query(description="Para qual campo é a imagem.")],
) -> BrandAssetOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/brand/assets/{asset_id}",
    response_class=Response,
    responses={
        200: {"description": "A imagem.", **_IMAGEM},
        **error_responses(401, 403, 404, 409),
    },
    summary="Baixar uma imagem da marca",
    description="Exige `empresa.ver`. Só imagens da empresa ativa.",
)
async def baixar_imagem(ctx: Ver, db: DbDep, asset_id: UUID) -> Response:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/brand/publish",
    status_code=201,
    response_model=BrandVersionOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409),
    summary="Publicar o rascunho",
    description=(
        "Exige `marca.editar`. Cria a próxima versão com os tokens calculados (cores corrigidas "
        "por contraste quando preciso) e registra na auditoria. 409 `sem_mudancas` se o "
        "rascunho é igual à versão no ar."
    ),
)
async def publicar(ctx: Editar, db: DbDep) -> BrandVersionOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/brand/versions",
    response_model=list[BrandVersionSummary],
    responses=error_responses(401, 403, 409),
    summary="Versões publicadas, da mais nova para a mais antiga",
    description="Exige `marca.editar`.",
)
async def versoes(ctx: Editar, db: DbDep) -> list[BrandVersionSummary]:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/brand/versions/{version}/restore",
    status_code=201,
    response_model=BrandVersionOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409),
    summary="Voltar para uma versão anterior",
    description=(
        "Exige `marca.editar`. Publica uma versão nova com o conteúdo da versão escolhida e "
        "troca o rascunho por ele (as versões antigas nunca mudam). 404 "
        "`versao_nao_encontrada`; 409 `sem_mudancas` se já é o que está no ar."
    ),
)
async def restaurar(ctx: Editar, db: DbDep, version: Annotated[int, Path(ge=1)]) -> BrandVersionOut:
    raise _NAO_IMPLEMENTADO
