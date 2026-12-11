"""A CI falha se o contrato versionado divergir do código (ADR-0015 §8)."""

from sysordem_api.openapi_export import CONTRACT_PATH, render


def test_contrato_openapi_atualizado() -> None:
    assert CONTRACT_PATH.exists(), "rode: uv run python -m sysordem_api.openapi_export"
    assert CONTRACT_PATH.read_text(encoding="utf-8") == render(), (
        "contrato desatualizado; rode: uv run python -m sysordem_api.openapi_export"
    )
