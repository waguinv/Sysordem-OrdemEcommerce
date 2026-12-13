"""Frete sem banco: adaptador Melhor Envio com HTTP simulado, tradução da cotação e ordem das
opções (ADR-0032)."""

import asyncio
import functools
import json
from collections.abc import Callable, Coroutine
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2 as httpx
import pytest

from sysordem_api.config import Settings
from sysordem_api.shipping import registry
from sysordem_api.shipping.melhorenvio import MelhorEnvio, option_from
from sysordem_api.shipping.provider import (
    Option,
    ProviderAuthError,
    ProviderError,
    ProviderRejected,
    QuoteRequest,
    Volume,
)
from sysordem_api.shipping.schemas import QuoteIn
from sysordem_api.shipping.service import sort_options

SANDBOX = "https://sandbox.melhorenvio.com.br"


def sync(f: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., None]:
    @functools.wraps(f)
    def run(*a: Any, **k: Any) -> None:
        asyncio.run(f(*a, **k))

    return run


def _me(handler: Any, api_url: str = SANDBOX) -> MelhorEnvio:
    client = httpx.AsyncClient(base_url=api_url, transport=httpx.MockTransport(handler))
    return MelhorEnvio(
        client_id="123",
        client_secret="cs",
        redirect_uri="https://api.exemplo.com/api/v1/shipping/melhorenvio/callback",
        api_url=api_url,
        user_agent="Ordem+ (suporte@exemplo.com)",
        client=client,
    )


def test_endereco_de_autorizacao_pede_so_o_necessario() -> None:
    me = _me(lambda r: httpx.Response(500))
    url = me.authorization_url("estado")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith(f"{SANDBOX}/oauth/authorize?")
    assert q == {
        "client_id": "123",
        "redirect_uri": "https://api.exemplo.com/api/v1/shipping/melhorenvio/callback",
        "response_type": "code",
        "state": "estado",
        "scope": "shipping-calculate users-read",
    }
    assert me.live_mode is False
    assert _me(lambda r: httpx.Response(500), "https://melhorenvio.com.br").live_mode is True


@sync
async def test_troca_o_codigo_e_le_a_conta() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        if r.url.path == "/oauth/token":
            return httpx.Response(
                200,
                json={
                    "token_type": "Bearer",
                    "expires_in": 2592000,
                    "access_token": "AT",
                    "refresh_token": "RT",
                },
            )
        return httpx.Response(200, json={"id": "u-1", "firstname": "Ana", "lastname": "Loja"})

    tokens = await _me(handler).exchange_code("COD")
    assert (tokens.access_token, tokens.refresh_token, tokens.external_user_id) == (
        "AT",
        "RT",
        "u-1",
    )
    assert tokens.account_label == "Ana Loja"
    body = json.loads(seen[0].content)
    assert body == {
        "client_id": 123,
        "client_secret": "cs",
        "redirect_uri": "https://api.exemplo.com/api/v1/shipping/melhorenvio/callback",
        "grant_type": "authorization_code",
        "code": "COD",
    }
    assert all(r.headers["User-Agent"] == "Ordem+ (suporte@exemplo.com)" for r in seen)
    assert seen[1].headers["Authorization"] == "Bearer AT"


@sync
async def test_erros_do_provedor() -> None:
    with pytest.raises(ProviderAuthError):
        await _me(lambda r: httpx.Response(400, json={"error": "invalid_grant"})).refresh("x")
    req = QuoteRequest("01001000", "20040002", (Volume(500, 10, 15, 20),), Decimal("0"))
    with pytest.raises(ProviderAuthError):
        await _me(lambda r: httpx.Response(401)).quote("AT", req)
    with pytest.raises(ProviderRejected):
        await _me(lambda r: httpx.Response(422, json={"message": "invalid"})).quote("AT", req)
    with pytest.raises(ProviderError) as e:
        await _me(lambda r: httpx.Response(500, text="segredo")).quote("AT", req)
    assert "segredo" not in str(e.value)


@sync
async def test_cotacao_envia_volumes_em_kg_e_traduz() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(
            200,
            json=[
                {
                    "id": 1,
                    "name": "PAC",
                    "price": "37.79",
                    "custom_price": "35.10",
                    "delivery_range": {"min": 8, "max": 9},
                    "custom_delivery_range": {"min": 9, "max": 10},
                    "company": {"id": 1, "name": "Correios"},
                },
                {
                    "id": 3,
                    "name": ".Package",
                    "error": "Transportadora não atende este trecho.",
                    "company": {"id": 2, "name": "Jadlog"},
                },
            ],
        )

    req = QuoteRequest(
        "01001000", "20040002", (Volume(800, 10, 15, 20), Volume(300, 5, 5, 5)), Decimal("100")
    )
    options = await _me(handler).quote("AT", req)
    assert options == [
        Option("1", "PAC", "Correios", Decimal("35.10"), 9, 10),
        Option(
            "3", ".Package", "Jadlog", None, None, None, "Transportadora não atende este trecho."
        ),
    ]
    r = seen[0]
    assert (r.method, r.url.path) == ("POST", "/api/v2/me/shipment/calculate")
    body = json.loads(r.content)
    assert body["from"] == {"postal_code": "01001000"}
    assert body["to"] == {"postal_code": "20040002"}
    assert body["volumes"] == [
        {"height": 10, "width": 15, "length": 20, "weight": 0.8, "insurance_value": 50.0},
        {"height": 5, "width": 5, "length": 5, "weight": 0.3, "insurance_value": 50.0},
    ]


def test_linha_sem_preco_ou_sem_id() -> None:
    assert option_from({"name": "sem id"}) is None
    sem_preco = option_from({"id": 2, "name": "SEDEX"})
    assert sem_preco is not None and sem_preco.price is None and sem_preco.error == "Não atende"
    assert option_from({"id": 2, "name": "X", "price": "abc"}) == Option(
        "2", "X", None, None, None, None, "Não atende"
    )


def test_ordem_das_opcoes() -> None:
    out = sort_options(
        [
            Option("3", "Indisponível", None, None, None, None, "Não atende"),
            Option("2", "SEDEX", "Correios", Decimal("50"), 1, 2),
            Option("1", "PAC", "Correios", Decimal("30"), 5, 8),
        ]
    )
    assert [(o.service, o.available) for o in out] == [
        ("PAC", True),
        ("SEDEX", True),
        ("Indisponível", False),
    ]
    assert out[2].unavailable_reason == "Não atende" and out[0].unavailable_reason is None


def test_cep_e_limites_da_cotacao() -> None:
    q = QuoteIn.model_validate(
        {
            "to_zip_code": "20040-002",
            "volumes": [{"weight_grams": 1, "height_cm": 1, "width_cm": 1, "length_cm": 1}],
        }
    )
    assert q.to_zip_code == "20040002"
    for ruim in (
        {
            "to_zip_code": "123",
            "volumes": [{"weight_grams": 1, "height_cm": 1, "width_cm": 1, "length_cm": 1}],
        },
        {"to_zip_code": "20040002", "volumes": []},
        {
            "to_zip_code": "20040002",
            "volumes": [{"weight_grams": 30_001, "height_cm": 1, "width_cm": 1, "length_cm": 1}],
        },
    ):
        with pytest.raises(ValueError):
            QuoteIn.model_validate(ruim)


def test_registro_so_com_aplicacao_e_chave() -> None:
    base: dict[str, Any] = {"database_url": "postgresql://x", "redis_url": "redis://x"}
    assert registry.build(Settings(**base)) is None
    completo = base | {
        "payments_key": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=",
        "me_client_id": "1",
        "me_client_secret": "s",
        "me_redirect_uri": "https://api.exemplo.com/cb",
    }
    rt = registry.build(Settings(**completo))
    assert rt is not None and list(rt.providers) == ["melhorenvio"]
    assert rt.providers["melhorenvio"].live_mode is False  # sandbox por padrão
