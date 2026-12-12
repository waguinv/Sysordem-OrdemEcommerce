"""Máquina de estados do pedido (ADR-0022). Pura: o serviço consulta, os testes cobrem.

rascunho ──fechar──► aguardando_pagamento ──confirmar──► confirmado
    │                       │                                 │
    └──────cancelar─────────┴──(prazo vencido)──► cancelado ◄─┤ (até embalado)
                                                              ▼
              em_separacao ──► embalado ──► despachado ──► entregue
Retirada: confirmado ou embalado ──► entregue.
"""

from typing import Final

CLOSE: Final = {"rascunho": "aguardando_pagamento"}
CONFIRM: Final = {"aguardando_pagamento": "confirmado"}

# Antes da venda: só libera a reserva. Depois: estorna a venda (devolve ao estoque).
CANCEL_BEFORE_SALE: Final = frozenset({"rascunho", "aguardando_pagamento"})
CANCEL_AFTER_SALE: Final = frozenset({"confirmado", "em_separacao", "embalado"})

_FORWARD: Final = {
    "confirmado": {"em_separacao"},
    "em_separacao": {"embalado"},
    "embalado": {"despachado"},
    "despachado": {"entregue"},
}
_PICKUP_SHORTCUT: Final = {"confirmado": {"entregue"}, "embalado": {"entregue"}}

FINAL: Final = frozenset({"entregue", "cancelado"})


def can_advance(current: str, to: str, delivery_method: str) -> bool:
    """Avanço da expedição (só para a frente). Retirada pode pular para `entregue`."""
    if to in _FORWARD.get(current, set()):
        return True
    return delivery_method == "retirada" and to in _PICKUP_SHORTCUT.get(current, set())


def can_cancel(current: str) -> bool:
    return current in CANCEL_BEFORE_SALE or current in CANCEL_AFTER_SALE
