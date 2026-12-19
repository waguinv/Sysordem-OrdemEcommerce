"""Cadastro de produto por foto (AI-001, ADR-0041)."""

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from sysordem_api.ai import images, service
from sysordem_api.ai.provider import AIProvider, AIUnavailable
from sysordem_api.ai.schemas import ACCEPTED_TYPES, MAX_PHOTO_BYTES, AiUsageOut, ProductDraftOut
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, SettingsDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.plans import service as plans
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["ia"])

Editar = Annotated[TenantContext, Depends(require_permission(Permission.CATALOGO_EDITAR))]
_INDISPONIVEL = AppError(
    503,
    "ia_indisponivel",
    "O cadastro por foto está indisponível agora. Tente de novo mais tarde ou cadastre à mão.",
)
_GRANDE = AppError(413, "arquivo_grande", "A foto pode ter no máximo 5 MB.")
_FOTO: dict[str, Any] = {
    "content": {t: {"schema": {"type": "string", "format": "binary"}} for t in ACCEPTED_TYPES}
}


def get_ai(request: Request) -> AIProvider | None:
    found: AIProvider | None = getattr(request.app.state, "ai", None)
    return found


AiDep = Annotated[AIProvider | None, Depends(get_ai)]


async def _read_limited(request: Request) -> bytes:
    """Lê o corpo sem passar do limite: um envio gigante para no primeiro pedaço a mais."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_PHOTO_BYTES:
        raise _GRANDE
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_PHOTO_BYTES:
            raise _GRANDE
        chunks.append(chunk)
    return b"".join(chunks)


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
async def rascunho_por_foto(
    ctx: Editar, db: DbDep, request: Request, settings: SettingsDep, ai: AiDep
) -> ProductDraftOut:
    tenant_id, user_id = ctx.tenant_id, ctx.user.id
    data = await _read_limited(request)
    if ai is None:
        raise _INDISPONIVEL
    day = plans.today()
    # Empresa em dia e com saldo no limite do mês (402), antes de gastar qualquer coisa.
    await plans.check(db, ctx.tenant, operational=True, slot="ia_fotos_mes")
    if not service.under_budget(
        await service.platform_spent(db, day), settings.ai_monthly_budget_usd
    ):
        raise _INDISPONIVEL
    try:
        photo = await asyncio.to_thread(images.prepare, data, request.headers.get("content-type"))
    except images.PhotoRejected as e:
        raise AppError(e.status, e.code, e.message) from None
    cats, attrs = await service.load_catalog_names(db, tenant_id)
    await db.commit()  # não segura o banco enquanto a IA responde (vários segundos)

    try:
        answer = await ai.describe_product(photo.jpeg, service.hints_of(cats, attrs))
    except AIUnavailable:
        raise _INDISPONIVEL from None

    raw = answer.draft
    ok = raw is not None and raw.is_product
    await service.record(db, tenant_id, user_id, answer.usage, "ok" if ok else "sem_resultado", day)
    if raw is None or not ok:
        raise AppError(
            422,
            "ia_sem_resultado",
            "Não reconheci um produto nesta foto. Tente outra foto, com a peça inteira e boa "
            "luz, ou cadastre à mão. Esta tentativa não conta no seu limite.",
            {"avisos": raw.notes[:3] if raw else []},
        )
    return service.to_draft(raw, cats, attrs, await _usage(db, ctx, settings, ai))


async def _usage(
    db: DbDep, ctx: TenantContext, settings: SettingsDep, ai: AIProvider | None
) -> AiUsageOut:
    day = plans.today()
    plan = await plans.plan_of(db, ctx.tenant)
    used = await plans.count_usage(db, ctx.tenant_id, "ia_fotos_mes", day, pending_invites=False)
    available = ai is not None and service.under_budget(
        await service.platform_spent(db, day), settings.ai_monthly_budget_usd
    )
    return AiUsageOut(used=used, max=plans.limit_of(plan, "ia_fotos_mes"), available=available)


@router.get(
    "/ai/usage",
    response_model=AiUsageOut,
    responses=error_responses(401, 403, 409),
    summary="Uso da IA no mês",
    description="Exige `catalogo.editar`. Fotos analisadas no mês, limite do plano e se a IA "
    "está disponível agora.",
)
async def uso(ctx: Editar, db: DbDep, settings: SettingsDep, ai: AiDep) -> AiUsageOut:
    return await _usage(db, ctx, settings, ai)
