"""Automações: validações da configuração (AUT-001, ADR-0036), sem banco."""

from typing import Any

import pytest
from pydantic import ValidationError

from sysordem_api.automations.schemas import ALL_EVENTS, AutomationSettingsUpdate


def _cfg(**kw: Any) -> AutomationSettingsUpdate:
    return AutomationSettingsUpdate.model_validate(kw)


def test_padroes_desligado_com_todos_os_eventos() -> None:
    cfg = _cfg()
    assert (cfg.enabled, cfg.notify_email) == (False, None)
    assert tuple(cfg.events) == ALL_EVENTS
    assert (cfg.low_stock_threshold, cfg.daily_summary_hour) == (2, 20)


def test_ligar_exige_email_e_evento() -> None:
    _cfg(enabled=True, notify_email="loja@exemplo.com")
    with pytest.raises(ValidationError, match="e-mail"):
        _cfg(enabled=True)
    with pytest.raises(ValidationError, match="ao menos um evento"):
        _cfg(enabled=True, notify_email="loja@exemplo.com", events=[])
    # Desligado pode ficar sem e-mail e sem eventos.
    _cfg(enabled=False, events=[])


@pytest.mark.parametrize(
    "ruim",
    [
        {"events": ["pedido.novo", "pedido.novo"]},
        {"events": ["teste"]},  # teste só pelo botão, não é assinável
        {"events": ["pedido.cancelado"]},
        {"notify_email": "nao-e-email"},
        {"low_stock_threshold": -1},
        {"low_stock_threshold": 1000},
        {"daily_summary_hour": 24},
    ],
)
def test_configuracao_invalida(ruim: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _cfg(**ruim)
