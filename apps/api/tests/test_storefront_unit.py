"""Contrato da loja pública (WEB-001, ADR-0044), sem banco."""

import uuid

import pytest
from pydantic import BaseModel, ValidationError

from sysordem_api.main import app
from sysordem_api.storefront.schemas import (
    CartQuoteIn,
    CartQuoteOut,
    StoreOut,
    StoreProduct,
    StoreProductPage,
)

_SEGREDOS = ("cost", "custo", "sku", "barcode", "on_hand", "reserved", "supplier", "cpf", "email")


@pytest.mark.parametrize("modelo", [StoreOut, StoreProductPage, StoreProduct, CartQuoteOut])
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


def test_sacola_exige_csrf() -> None:
    op = app.openapi()["paths"]["/api/v1/storefront/{slug}/cart/quote"]["post"]
    assert any(p["name"] == "x-requested-with" for p in op["parameters"])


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
