"""Loja pública: vitrine, produto, sacola e imagens da marca, sem login (WEB-001, ADR-0044).

A empresa vem do `slug` do endereço, achada no servidor; nunca de um id enviado pelo navegador.
"""

import logging
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from redis.exceptions import RedisError

from sysordem_api.access import service as access
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, RedisDep, SettingsDep
from sysordem_api.auth.router import INDISPONIVEL
from sysordem_api.errors import AppError, error_responses
from sysordem_api.orders.router import IdempotencyKey
from sysordem_api.payments.registry import RuntimeDep
from sysordem_api.shipping.registry import ShippingDep
from sysordem_api.storage import StorageDep
from sysordem_api.storefront import checkout, service
from sysordem_api.storefront.schemas import (
    CartQuoteIn,
    CartQuoteOut,
    StoreDeliveryIn,
    StoreDeliveryOut,
    StoreOrderCreated,
    StoreOrderIn,
    StoreOrderOut,
    StoreOut,
    StorePixOut,
    StoreProduct,
    StoreProductPage,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/storefront/{slug}", tags=["loja"])

# Conferências de sacola por IP na janela do login; generoso para quem navega de verdade.
MAX_QUOTES_PER_IP = 120
# Cada consulta de entrega pode chamar a transportadora; cada pedido reserva estoque (ADR-0045).
MAX_DELIVERY_PER_IP = 60
MAX_ORDERS_PER_IP = 10
MAX_PIX_PER_IP = 30
_CACHE = "public, max-age=60"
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
_LIMITE = "429 `tentativas_demais` acima do limite por IP; 503 se o controle estiver fora do ar."

Token = Annotated[
    str,
    Path(
        min_length=43,
        max_length=43,
        pattern=r"^[A-Za-z0-9_-]{43}$",
        description="Código secreto do pedido, devolvido só na criação.",
    ),
]


def _erro(e: service.StoreError) -> AppError:
    return AppError(e.status, e.code, e.message, e.details)


async def _limite(
    redis: RedisDep, settings: SettingsDep, request: Request, nome: str, maximo: int
) -> None:
    """Limite por IP na janela do login. Redis fora do ar: 503 (falha fechada)."""
    ip = request.client.host if request.client else "desconhecido"
    try:
        await access.check_limit(redis, f"loja-{nome}:{ip}", maximo, settings.login_window_s)
    except RedisError:
        log.error("controle de tentativas indisponível (Redis)")
        raise INDISPONIVEL from None
    except access.AccessError as e:
        wait = e.retry_after_s or settings.login_window_s
        raise AppError(
            429,
            "tentativas_demais",
            "Muitas tentativas. Aguarde alguns minutos e tente de novo.",
            {"retry_after_s": wait},
            headers={"Retry-After": str(wait)},
        ) from None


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
async def loja(slug: Slug, db: DbDep, payments_rt: RuntimeDep, response: Response) -> StoreOut:
    try:
        tenant = await service.open_store(db, slug)
    except service.StoreError as e:
        raise _erro(e) from None
    response.headers["Cache-Control"] = _CACHE
    out = await service.store_out(db, tenant)
    whatsapp, info = await checkout.checkout_info(db, payments_rt, tenant)
    return out.model_copy(update={"whatsapp": whatsapp, "checkout": info})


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
    try:
        tenant = await service.open_store(db, slug)
        page = await service.list_products(
            db, tenant, q=q, category_id=category_id, limit=limit, cursor=cursor
        )
    except service.StoreError as e:
        raise _erro(e) from None
    response.headers["Cache-Control"] = _CACHE
    return page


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
    try:
        tenant = await service.open_store(db, slug)
        found = await service.get_product(db, tenant, code)
    except service.StoreError as e:
        raise _erro(e) from None
    response.headers["Cache-Control"] = _CACHE
    return found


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
async def conferir_sacola(
    slug: Slug,
    body: CartQuoteIn,
    request: Request,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> CartQuoteOut:
    await _limite(redis, settings, request, "sacola", MAX_QUOTES_PER_IP)
    try:
        tenant = await service.open_store(db, slug)
        return await service.quote_cart(db, tenant, body)
    except service.StoreError as e:
        raise _erro(e) from None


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
async def imagem(slug: Slug, asset_id: UUID, db: DbDep, storage: StorageDep) -> Response:
    try:
        tenant = await service.open_store(db, slug)
        found = await service.published_asset(db, storage, tenant, asset_id)
    except service.StoreError as e:
        raise _erro(e) from None
    return Response(
        content=found.content,
        media_type=found.content_type,
        headers={
            # A imagem de um id nunca muda e é pública (só a da marca publicada chega aqui).
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": f'"{found.sha256}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


# ---------- finalização do pedido (WEB-002, ADR-0045) ----------


@router.post(
    "/delivery-options",
    response_model=StoreDeliveryOut,
    dependencies=_CSRF,
    responses=error_responses(404, 422, 429, 503),
    summary="Opções de entrega para o CEP",
    description=(
        "Sem login. Confere a sacola no servidor (o subtotal do frete grátis vem daí) e devolve "
        "as opções que a loja oferece para o CEP, com preço e prazo. Sem CEP, só a retirada. "
        f"Problema na transportadora não é erro: as opções dela somem. {_LIMITE} {_LOJA_404}"
    ),
)
async def opcoes_de_entrega(
    slug: Slug,
    body: StoreDeliveryIn,
    request: Request,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
    shipping_rt: ShippingDep,
) -> StoreDeliveryOut:
    await _limite(redis, settings, request, "entrega", MAX_DELIVERY_PER_IP)
    try:
        tenant = await service.open_store(db, slug)
        return await checkout.delivery_options(db, shipping_rt, tenant, body)
    except service.StoreError as e:
        raise _erro(e) from None


@router.post(
    "/orders",
    response_model=StoreOrderCreated,
    status_code=201,
    dependencies=_CSRF,
    responses={
        200: {
            "model": StoreOrderCreated,
            "description": "Reenvio com a mesma `Idempotency-Key`: o mesmo pedido.",
        },
        **error_responses(404, 409, 422, 429, 503),
    },
    summary="Fazer o pedido",
    description=(
        "Sem login. Cria o pedido do canal `loja` já fechado (`aguardando_pagamento`): preço, "
        "atacado e frete recalculados no servidor e estoque reservado. Vence no prazo dos pedidos "
        "online (`pix`) ou dos manuais (`combinar`). 409: `total_mudou` (o total calculado é "
        "outro; `details.total` traz o novo), `estoque_insuficiente`, `entrega_indisponivel` "
        "(a opção não vale mais para o CEP) ou `pix_indisponivel` (a loja não recebe Pix online). "
        f"Nenhum 409 deixa pedido nem reserva. {_LIMITE} {_LOJA_404}"
    ),
)
async def fazer_pedido(
    slug: Slug,
    body: StoreOrderIn,
    idempotency_key: IdempotencyKey,
    request: Request,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
    payments_rt: RuntimeDep,
    shipping_rt: ShippingDep,
) -> StoreOrderCreated:
    await _limite(redis, settings, request, "pedido", MAX_ORDERS_PER_IP)
    try:
        tenant = await service.open_store(db, slug)
        out, created = await checkout.create_order(
            db, payments_rt, shipping_rt, tenant, body, idempotency_key
        )
    except service.StoreError as e:
        raise _erro(e) from None
    response.headers["Cache-Control"] = "no-store"
    if not created:
        response.status_code = 200
    return out


@router.get(
    "/orders/{token}",
    response_model=StoreOrderOut,
    responses=error_responses(404, 422),
    summary="Página do pedido",
    description=(
        "Sem login, pelo código secreto. Mostra o estado, os itens, os valores, a entrega e só os "
        "dados que a própria pessoa digitou. Código desconhecido ou de outra loja: 404 "
        f"`pedido_nao_encontrado`. Não guarda em cache. {_LOJA_404}"
    ),
)
async def ver_pedido(
    slug: Slug, token: Token, db: DbDep, payments_rt: RuntimeDep, response: Response
) -> StoreOrderOut:
    try:
        tenant = await service.open_store(db, slug)
        out = await checkout.get_order(db, payments_rt, tenant, token)
    except service.StoreError as e:
        raise _erro(e) from None
    response.headers["Cache-Control"] = "no-store"
    return out


@router.post(
    "/orders/{token}/pix",
    response_model=StorePixOut,
    dependencies=_CSRF,
    responses=error_responses(404, 409, 422, 429, 502, 503),
    summary="Pix do pedido",
    description=(
        "Sem login, pelo código secreto. Gera o Pix no valor do pedido (vence junto com ele) ou "
        "devolve o que já está pendente, sem cobrar duas vezes. O pedido é confirmado sozinho "
        "quando o provedor avisa o pagamento. 409 `pedido_nao_aguarda_pagamento` ou "
        "`pix_indisponivel`; 422 `email_pagador_obrigatorio` (pedido sem e-mail); 502 "
        f"`provedor_fora_do_ar` (tente de novo). {_LIMITE} {_LOJA_404}"
    ),
)
async def pix_do_pedido(
    slug: Slug,
    token: Token,
    request: Request,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
    payments_rt: RuntimeDep,
) -> StorePixOut:
    await _limite(redis, settings, request, "pix", MAX_PIX_PER_IP)
    try:
        tenant = await service.open_store(db, slug)
        out = await checkout.order_pix(db, payments_rt, tenant, token)
    except service.StoreError as e:
        raise _erro(e) from None
    response.headers["Cache-Control"] = "no-store"
    return out
