"""Planos e limites (SUB-001, ADR-0040): contrato do painel, sem banco."""

from sysordem_api.main import app
from sysordem_api.plans.schemas import FEATURES, LIMIT_KEYS, TRIAL_DAYS


def test_rota_do_plano_no_contrato() -> None:
    spec = app.openapi()
    assert "get" in spec["paths"]["/api/v1/tenant/plan"]
    out = spec["components"]["schemas"]["TenantPlanOut"]["properties"]
    assert {"plan_code", "situation", "access_until", "limits", "features", "trial"} <= set(out)


def test_api_da_central_fica_fora_do_contrato_publico() -> None:
    assert not [p for p in app.openapi()["paths"] if p.startswith("/api/central")]


def test_valores_do_dono() -> None:
    assert TRIAL_DAYS == 14  # decisão do dono em 15/12/2026 (ADR-0040)
    assert set(LIMIT_KEYS) == {"produtos", "usuarios", "pedidos_mes"}
    assert set(FEATURES) == {"pagamentos_online", "frete_integrado", "automacoes", "pdv", "atacado"}
