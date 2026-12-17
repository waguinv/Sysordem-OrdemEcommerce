"""Contrato da loja pública (WEB-001/002, ADR-0044/0045), sem banco."""

import uuid

import pytest
from pydantic import BaseModel, ValidationError

from sysordem_api.main import app
from sysordem_api.storefront.schemas import (
    CartQuoteIn,
    CartQuoteOut,
    StoreDeliveryIn,
    StoreDeliveryOut,
    StoreOrderIn,
    StoreOrderOut,
    StoreOut,
    StoreProduct,
    StoreProductPage,
)

_SEGREDOS = ("cost", "custo", "sku", "barcode", "on_hand", "reserved", "supplier", "cpf", "email")


@pytest.mark.parametrize(
    "modelo", [StoreOut, StoreProductPage, StoreProduct, CartQuoteOut, StoreDeliveryOut]
)
def test_nada_interno_no_formato_publico(modelo: type[BaseModel]) -> None:
    texto = str(modelo.model_json_schema()).lower()
    for proibido in _SEGREDOS:
        assert f"'{proibido}'" not in texto, proibido


def test_rotas_sem_login_no_contrato() -> None:
    paths = app.openapi()["paths"]
    base = "/api/v1/storefront/{slug}"
    for path, metodo in (
        (base, "get"),
        (f"{base}/products", "get"),
        (f"{base}/products/{{code}}", "get"),
        (f"{base}/cart/quote", "post"),
        (f"{base}/assets/{{asset_id}}", "get"),
        (f"{base}/delivery-options", "post"),
        (f"{base}/orders", "post"),
        (f"{base}/orders/{{token}}", "get"),
        (f"{base}/orders/{{token}}/pix", "post"),
    ):
        op = paths[path][metodo]
        assert op["tags"] == ["loja"]
        assert "401" not in op["responses"], path  # sem login


def test_slug_validado_e_nenhum_id_de_empresa_aceito() -> None:
    op = app.openapi()["paths"]["/api/v1/storefront/{slug}/products"]["get"]
    nomes = {p["name"] for p in op["parameters"]}
    assert "tenant_id" not in nomes
    slug = next(p for p in op["parameters"] if p["name"] == "slug")
    assert slug["schema"]["maxLength"] == 40


@pytest.mark.parametrize(
    "rota", ["/cart/quote", "/delivery-options", "/orders", "/orders/{token}/pix"]
)
def test_rotas_que_gravam_exigem_csrf(rota: str) -> None:
    op = app.openapi()["paths"][f"/api/v1/storefront/{{slug}}{rota}"]["post"]
    assert any(p["name"] == "x-requested-with" for p in op["parameters"])


def test_pedido_exige_chave_de_repeticao() -> None:
    op = app.openapi()["paths"]["/api/v1/storefront/{slug}/orders"]["post"]
    chave = next(p for p in op["parameters"] if p["name"] == "Idempotency-Key")
    assert chave["required"] is True


def test_sacola_limites() -> None:
    v = uuid.uuid4()
    with pytest.raises(ValidationError):
        CartQuoteIn.model_validate({"items": []})
    with pytest.raises(ValidationError):
        CartQuoteIn.model_validate({"items": [{"variant_id": str(v), "quantity": 0}]})
    with pytest.raises(ValidationError):
        CartQuoteIn.model_validate({"items": [{"variant_id": str(v), "quantity": 100}]})
    with pytest.raises(ValidationError):
        dupla = [{"variant_id": str(v), "quantity": n} for n in (1, 2)]
        CartQuoteIn.model_validate({"items": dupla})
    ok = CartQuoteIn.model_validate({"items": [{"variant_id": str(v), "quantity": 99}]})
    assert ok.items[0].quantity == 99


def test_sacola_nao_recebe_preco() -> None:
    campos = CartQuoteIn.model_json_schema()["$defs"]["CartItemIn"]["properties"]
    assert set(campos) == {"variant_id", "quantity"}


def _pedido(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "items": [{"variant_id": str(uuid.uuid4()), "quantity": 2}],
        "customer": {"name": "  Maria   Souza ", "whatsapp": "(11) 98765-4321"},
        "delivery": {"option_id": "retirada"},
        "payment": "combinar",
        "expected_total": "120.00",
    }
    base.update(extra)
    return base


def test_pedido_normaliza_dados_do_cliente() -> None:
    p = StoreOrderIn.model_validate(_pedido())
    assert p.customer.name == "Maria Souza"
    assert p.customer.whatsapp == "11987654321"
    assert p.customer.email is None and p.customer.cpf is None


def test_pix_pede_email() -> None:
    with pytest.raises(ValidationError, match="e-mail"):
        StoreOrderIn.model_validate(_pedido(payment="pix"))
    cliente = {"name": "Maria", "whatsapp": "11987654321", "email": "maria@exemplo.com.br"}
    assert StoreOrderIn.model_validate(_pedido(payment="pix", customer=cliente))


def test_entrega_exige_endereco_e_retirada_nao_leva() -> None:
    endereco = {
        "zip_code": "01310-100",
        "street": "Av. Paulista",
        "number": "1000",
        "district": "Bela Vista",
        "city": "São Paulo",
        "state": "SP",
    }
    with pytest.raises(ValidationError):
        StoreOrderIn.model_validate(_pedido(delivery={"option_id": "zona:abc"}))
    with pytest.raises(ValidationError):
        StoreOrderIn.model_validate(
            _pedido(delivery={"option_id": "retirada", "address": endereco})
        )
    ok = StoreOrderIn.model_validate(_pedido(delivery={"option_id": "zona:a", "address": endereco}))
    assert ok.delivery.address is not None and ok.delivery.address.zip_code == "01310100"


def test_cpf_e_whatsapp_invalidos() -> None:
    with pytest.raises(ValidationError, match="CPF"):
        StoreOrderIn.model_validate(
            _pedido(customer={"name": "Maria", "whatsapp": "11987654321", "cpf": "111.111.111-11"})
        )
    with pytest.raises(ValidationError, match="WhatsApp"):
        StoreOrderIn.model_validate(_pedido(customer={"name": "Maria", "whatsapp": "1234"}))


def test_pedido_e_entrega_nao_recebem_preco() -> None:
    for modelo in (StoreOrderIn, StoreDeliveryIn):
        schema = modelo.model_json_schema()
        assert set(schema["$defs"]["CartItemIn"]["properties"]) == {"variant_id", "quantity"}
    entrega = StoreOrderIn.model_json_schema()["$defs"]["StoreDeliveryChoice"]["properties"]
    assert set(entrega) == {"option_id", "address"}  # o preço do frete é do servidor


def test_pagina_do_pedido_nao_mostra_cpf() -> None:
    texto = str(StoreOrderOut.model_json_schema()).lower()
    assert "'cpf'" not in texto and "cost" not in texto and "'sku'" not in texto
