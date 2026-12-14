"""Formas de entrega sem banco (SHP-002, ADR-0034): frete grátis, ordem das opções, validações e a
lista de serviços do Melhor Envio com HTTP simulado."""

import asyncio
from decimal import Decimal

import httpx2 as httpx
import pytest
from pydantic import ValidationError

from sysordem_api.shipping.delivery_schemas import (
    CarrierConfig,
    DeliveryOptionsIn,
    DeliverySettingsUpdate,
    DeliveryZoneIn,
    FreeShippingConfig,
)
from sysordem_api.shipping.delivery_service import Candidate, finish
from sysordem_api.shipping.melhorenvio import MelhorEnvio
from sysordem_api.shipping.provider import ProviderAuthError, Service

D = Decimal
RETIRADA = Candidate("retirada", "retirada", "Retirar na loja", None, D("0"), 0, 0, "Rua A, 1")
ZONA = Candidate("zona:1", "entrega_propria", "Centro", None, D("8.00"), 0, 1)
PAC = Candidate("melhorenvio:1", "transportadora", "PAC", "Correios", D("31.90"), 6, 8)
SEDEX = Candidate("melhorenvio:2", "transportadora", "SEDEX", "Correios", D("52.40"), 1, 2)
TODOS = [SEDEX, PAC, ZONA, RETIRADA]


def _resumo(free: FreeShippingConfig, subtotal: str) -> list[tuple[str, str, str | None, bool]]:
    return [
        (o.id, str(o.price), None if o.original_price is None else str(o.original_price), o.free)
        for o in finish(TODOS, free, D(subtotal))
    ]


def test_sem_frete_gratis_retirada_primeiro_depois_mais_barato() -> None:
    assert _resumo(FreeShippingConfig(), "500") == [
        ("retirada", "0", None, True),
        ("zona:1", "8.00", None, False),
        ("melhorenvio:1", "31.90", None, False),
        ("melhorenvio:2", "52.40", None, False),
    ]


def test_frete_gratis_so_a_partir_do_minimo() -> None:
    free = FreeShippingConfig(min_amount=D("200"), applies_to=["entrega_propria", "transportadora"])
    abaixo = _resumo(free, "199.99")
    assert all(orig is None for _, _, orig, _ in abaixo)
    assert _resumo(free, "200.00") == [
        ("retirada", "0", None, True),
        ("zona:1", "0.00", "8.00", True),  # empate no preço: o mais rápido primeiro
        ("melhorenvio:1", "0.00", "31.90", True),  # só a transportadora mais barata
        ("melhorenvio:2", "52.40", None, False),
    ]


def test_frete_gratis_so_para_o_tipo_escolhido() -> None:
    so_zona = FreeShippingConfig(min_amount=D("100"), applies_to=["entrega_propria"])
    assert [(i, p) for i, p, _, _ in _resumo(so_zona, "150")] == [
        ("retirada", "0"),
        ("zona:1", "0.00"),
        ("melhorenvio:1", "31.90"),
        ("melhorenvio:2", "52.40"),
    ]
    so_transp = FreeShippingConfig(min_amount=D("100"), applies_to=["transportadora"])
    assert [(i, p) for i, p, _, _ in _resumo(so_transp, "150")] == [
        ("retirada", "0"),
        ("melhorenvio:1", "0.00"),
        ("zona:1", "8.00"),
        ("melhorenvio:2", "52.40"),
    ]


def test_validacoes_da_configuracao() -> None:
    with pytest.raises(ValidationError, match="a quais tipos"):
        FreeShippingConfig(min_amount=D("100"))
    with pytest.raises(ValidationError, match="repetido"):
        FreeShippingConfig(min_amount=D("1"), applies_to=["transportadora", "transportadora"])
    with pytest.raises(ValidationError, match="serviço repetido"):
        CarrierConfig(services=["1", "1"])
    with pytest.raises(ValidationError):
        CarrierConfig(extra_fee=D("-1"))
    with pytest.raises(ValidationError):
        DeliverySettingsUpdate.model_validate({"pickup": {"ready_in_days": 31}})
    vazio = DeliverySettingsUpdate()
    assert not (vazio.pickup.enabled or vazio.local_delivery.enabled or vazio.carrier.enabled)


def test_validacoes_da_faixa_e_do_calculo() -> None:
    z = DeliveryZoneIn(name="  Centro ", zip_start="01000-000", zip_end="01099999", fee=D("5"))
    assert (z.name, z.zip_start, z.zip_end) == ("Centro", "01000000", "01099999")
    with pytest.raises(ValidationError, match="inicial maior"):
        DeliveryZoneIn(name="X", zip_start="02000000", zip_end="01000000", fee=D("5"))
    with pytest.raises(ValidationError, match="mínimo maior"):
        DeliveryZoneIn(
            name="X", zip_start="01000000", zip_end="01000000", fee=D("5"), days_min=3, days_max=1
        )
    with pytest.raises(ValidationError):
        DeliveryZoneIn(name="   ", zip_start="01000000", zip_end="01000000", fee=D("5"))
    assert DeliveryOptionsIn(subtotal=D("10")).to_zip_code is None
    with pytest.raises(ValidationError):
        DeliveryOptionsIn(to_zip_code="123", subtotal=D("10"))
    with pytest.raises(ValidationError):
        DeliveryOptionsIn(subtotal=D("10"), volumes=[])


def _me(handler: object) -> MelhorEnvio:
    url = "https://sandbox.melhorenvio.com.br"
    client = httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(handler))  # type: ignore[arg-type]
    return MelhorEnvio(
        client_id="123",
        client_secret="cs",
        redirect_uri="https://api.exemplo.com/cb",
        api_url=url,
        user_agent="Ordem+ (suporte@exemplo.com)",
        client=client,
    )


def test_lista_de_servicos_do_melhor_envio() -> None:
    vistos: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        vistos.append(r)
        return httpx.Response(
            200,
            json=[
                {"id": 1, "name": "PAC", "company": {"id": 1, "name": "Correios"}},
                {"id": 3, "name": ".Package", "company": {"name": "Jadlog"}},
                {"name": "sem id"},
                "lixo",
            ],
        )

    found = asyncio.run(_me(handler).services("tok"))
    assert found == [Service("1", "PAC", "Correios"), Service("3", ".Package", "Jadlog")]
    r = vistos[0]
    assert (r.method, r.url.path) == ("GET", "/api/v2/me/shipment/services")
    assert r.headers["Authorization"] == "Bearer tok"
    assert r.headers["User-Agent"] == "Ordem+ (suporte@exemplo.com)"

    with pytest.raises(ProviderAuthError):
        asyncio.run(_me(lambda r: httpx.Response(401)).services("tok"))
