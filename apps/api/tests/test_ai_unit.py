"""Contrato do cadastro por foto (AI-001, ADR-0041), sem banco."""

from sysordem_api.ai.schemas import ProductDraftOut
from sysordem_api.main import app


def test_rascunho_nunca_tem_preco() -> None:
    campos = set(ProductDraftOut.model_fields)
    assert not campos & {"price", "cost", "preco", "custo"}


def test_rotas_no_contrato() -> None:
    paths = app.openapi()["paths"]
    foto = paths["/api/v1/ai/product-draft"]["post"]
    assert set(foto["requestBody"]["content"]) == {"image/png", "image/jpeg", "image/webp"}
    assert {"402", "413", "415", "503"} <= set(foto["responses"])
    assert "get" in paths["/api/v1/ai/usage"]
