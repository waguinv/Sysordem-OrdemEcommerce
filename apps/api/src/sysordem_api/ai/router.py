"""Cadastro de produto por foto (AI-001, ADR-0041). Respostas 501 até a parte 2."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from sysordem_api.ai.schemas import ACCEPTED_TYPES, AiUsageOut, ProductDraftOut
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["ia"])

Editar = Annotated[TenantContext, Depends(require_permission(Permission.CATALOGO_EDITAR))]
_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")
_FOTO: dict[str, Any] = {
    "content": {t: {"schema": {"type": "string", "format": "binary"}} for t in ACCEPTED_TYPES}
}


@router.post(
    "/ai/product-draft",
    response_model=ProductDraftOut,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 402, 403, 409, 413, 415, 422, 503),
    openapi_extra={"requestBody": {"required": True, **_FOTO}},
    summary="Sugerir cadastro de produto a partir de uma foto",
    description=(
        "Exige `catalogo.editar`. O corpo é a própria foto (`Content-Type` image/png, "
        "image/jpeg ou image/webp), até 5 MB. Devolve um **rascunho**: nada é gravado no "
        "catálogo e a foto não é guardada. A pessoa revisa e salva pelo `POST /products`; o "
        "preço é sempre digitado por ela. Conta 1 no limite mensal `ia_fotos_mes` do plano "
        "(só quando a IA responde). Erros: 402 `limite_do_plano` (`details`: limite, uso, "
        "maximo) e `assinatura_bloqueada`; 413 `arquivo_grande`; 415 `formato_nao_aceito`; "
        "422 `imagem_invalida` e `ia_sem_resultado` (a foto não mostra um produto); 503 "
        "`ia_indisponivel` (IA pausada ou fora do ar; tentar de novo mais tarde)."
    ),
)
async def rascunho_por_foto(ctx: Editar, db: DbDep, request: Request) -> ProductDraftOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/ai/usage",
    response_model=AiUsageOut,
    responses=error_responses(401, 403, 409),
    summary="Uso da IA no mês",
    description="Exige `catalogo.editar`. Fotos analisadas no mês, limite do plano e se a IA "
    "está disponível agora.",
)
async def uso(ctx: Editar, db: DbDep) -> AiUsageOut:
    raise _NAO_IMPLEMENTADO
