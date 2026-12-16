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


# ---------- períodos e contas (ADR-0042) ----------

from datetime import date  # noqa: E402
from decimal import Decimal  # noqa: E402

from sysordem_api.dashboard import periodos as P  # noqa: E402
from sysordem_api.dashboard.service import montar_resumo, montar_serie  # noqa: E402


def test_janela_7d_e_anterior_do_mesmo_tamanho() -> None:
    j = P.janela("7d", date(2026, 12, 16))
    assert (j.inicio, j.fim) == (date(2026, 12, 10), date(2026, 12, 16))
    assert (j.inicio_anterior, j.fim_anterior) == (date(2026, 12, 3), date(2026, 12, 9))


def test_janela_mes_e_mes_anterior() -> None:
    j = P.janela("mes", date(2026, 3, 5))
    assert (j.inicio, j.fim, j.inicio_anterior, j.fim_anterior) == (
        date(2026, 3, 1),
        date(2026, 3, 5),
        date(2026, 2, 24),
        date(2026, 2, 28),
    )
    j = P.janela("mes_anterior", date(2026, 3, 5))
    assert (j.inicio, j.fim) == (date(2026, 2, 1), date(2026, 2, 28))
    assert (j.inicio_anterior, j.fim_anterior) == (date(2026, 1, 4), date(2026, 1, 31))


def test_janela_12m_por_mes() -> None:
    j = P.janela("12m", date(2026, 12, 16))
    assert (j.inicio, j.fim, j.mensal) == (date(2026, 1, 1), date(2026, 12, 16), True)
    assert (j.inicio_anterior, j.fim_anterior) == (date(2025, 1, 1), date(2025, 12, 31))


def test_limite_e_meia_noite_de_brasilia() -> None:
    assert P.limite(date(2026, 12, 16)).isoformat() == "2026-12-16T03:00:00+00:00"


def test_variacao_sem_base_e_nula() -> None:
    assert P.variacao(10, 0) is None
    assert P.variacao(150, 100) == 50.0
    assert P.variacao(50, 100) == -50.0


def _bruto(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "vendas": 0, "bruto": Decimal(0), "descontos": Decimal(0), "frete": Decimal(0),
        "clientes": 0, "cancelamentos": 0, "valor_cancelado": Decimal(0), "custo": Decimal(0),
        "itens_com_custo": Decimal(0), "itens": Decimal(0),
    }  # fmt: skip
    return base | kw


def test_resumo_receita_ticket_e_margem() -> None:
    atual = _bruto(
        vendas=4, bruto=Decimal("1000"), descontos=Decimal("100"), custo=Decimal("400"),
        itens_com_custo=Decimal("1000"), itens=Decimal("1000"),
    )  # fmt: skip
    anterior = _bruto(vendas=2, bruto=Decimal("500"))
    r = montar_resumo(atual, anterior, ver_custos=True)
    assert r.receita_liquida.valor == "900.00"
    assert r.receita_liquida.comparacao.variacao_pct == 80.0
    assert r.ticket_medio.valor == "225.00"
    assert r.margem_estimada is not None and r.margem_estimada.valor == "500.00"
    assert (r.margem_pct, r.custo_cobertura_pct) == (55.6, 100.0)


def test_margem_so_sobre_a_parte_com_custo() -> None:
    atual = _bruto(
        vendas=1, bruto=Decimal("200"), custo=Decimal("60"),
        itens_com_custo=Decimal("100"), itens=Decimal("200"),
    )  # fmt: skip
    r = montar_resumo(atual, _bruto(), ver_custos=True)
    assert r.custo_cobertura_pct == 50.0
    assert r.margem_estimada is not None and r.margem_estimada.valor == "40.00"
    assert r.margem_pct == 40.0


def test_sem_custos_ver_nao_mostra_custo_nem_margem() -> None:
    r = montar_resumo(_bruto(vendas=1, bruto=Decimal("10")), _bruto(), ver_custos=False)
    assert (r.custo, r.margem_estimada, r.margem_pct, r.custo_cobertura_pct) == (None,) * 4


def test_serie_preenche_dias_sem_venda_e_alinha_o_anterior() -> None:
    j = P.janela("7d", date(2026, 12, 16))
    pontos = montar_serie(
        j, {date(2026, 12, 12): (Decimal("30"), 2)}, {date(2026, 12, 5): (Decimal("10"), 1)}
    )
    assert len(pontos) == 7
    p = next(p for p in pontos if p.dia == date(2026, 12, 12))
    assert (p.receita, p.vendas, p.receita_anterior) == ("30.00", 2, "10.00")
    assert pontos[0].receita == "0.00"
