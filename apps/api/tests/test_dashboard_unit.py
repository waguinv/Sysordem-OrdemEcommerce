"""Contrato do dashboard (DSH-001, ADR-0042), sem banco."""

from sysordem_api.dashboard.schemas import DashboardOut, Resumo
from sysordem_api.main import app


def test_custo_e_margem_podem_faltar_sem_permissao() -> None:
    for campo in ("custo", "margem_estimada", "margem_pct"):
        assert not Resumo.model_fields[campo].is_required()
    assert not DashboardOut.model_fields["estoque"].is_required()


def test_sem_dado_pessoal_no_formato() -> None:
    texto = str(DashboardOut.model_json_schema()).lower()
    for proibido in ("cpf", "email", "phone", "telefone", "document"):
        assert proibido not in texto


def test_rota_no_contrato() -> None:
    op = app.openapi()["paths"]["/api/v1/dashboard"]["get"]
    periodo = next(p for p in op["parameters"] if p["name"] == "periodo")
    assert periodo["schema"]["enum"] == ["7d", "30d", "90d", "mes", "mes_anterior", "12m"]
