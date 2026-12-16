"""Janelas do dashboard (ADR-0042): período atual e o anterior de mesmo tamanho, em Brasília."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sysordem_api.dashboard.schemas import Periodo

FUSO = ZoneInfo("America/Sao_Paulo")
_DIAS = {"7d": 7, "30d": 30, "90d": 90}


@dataclass(frozen=True)
class Janela:
    inicio: date
    fim: date  # inclusive
    inicio_anterior: date
    fim_anterior: date
    mensal: bool = False

    @property
    def dias(self) -> int:
        return (self.fim - self.inicio).days + 1


def _mes_anterior(d: date) -> date:
    return (d.replace(day=1) - timedelta(days=1)).replace(day=1)


def _somar_meses(d: date, meses: int) -> date:
    m = d.month - 1 + meses
    return date(d.year + m // 12, m % 12 + 1, 1)


def janela(periodo: Periodo, hoje: date) -> Janela:
    if periodo in _DIAS:
        n = _DIAS[periodo]
        inicio = hoje - timedelta(days=n - 1)
        return Janela(inicio, hoje, inicio - timedelta(days=n), inicio - timedelta(days=1))
    if periodo == "12m":
        inicio = _somar_meses(hoje.replace(day=1), -11)
        return Janela(
            inicio, hoje, _somar_meses(inicio, -12), inicio - timedelta(days=1), mensal=True
        )
    if periodo == "mes":
        inicio = hoje.replace(day=1)
        n = (hoje - inicio).days + 1
    else:  # mes_anterior
        inicio = _mes_anterior(hoje)
        hoje = hoje.replace(day=1) - timedelta(days=1)
        n = (hoje - inicio).days + 1
    return Janela(inicio, hoje, inicio - timedelta(days=n), inicio - timedelta(days=1))


def limite(d: date) -> datetime:
    """Meia-noite de Brasília daquele dia, em UTC (para comparar com `created_at`)."""
    return datetime.combine(d, time(0), tzinfo=FUSO).astimezone(UTC)


def variacao(atual: float, anterior: float) -> float | None:
    """Variação em %; sem base (anterior 0) é None, nunca infinito."""
    if anterior == 0:
        return None
    return round((atual - anterior) / abs(anterior) * 100, 1)
