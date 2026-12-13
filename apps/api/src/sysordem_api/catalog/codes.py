"""Código interno das variantes (CAT-002, ADR-0026): EAN-13 com prefixo 20.

`20` é a faixa de circulação restrita do GS1 (uso dentro da loja). Depois do prefixo vêm 10
dígitos da sequência da empresa e o dígito verificador.
"""

import re

PREFIX = "20"
MAX_SEQUENCE = 10**10 - 1
_FORMAT = re.compile(r"^20[0-9]{11}$")


def ean13_check_digit(body: str) -> str:
    """Dígito verificador do EAN-13 para os 12 primeiros dígitos."""
    if len(body) != 12 or not body.isdigit():
        raise ValueError("o EAN-13 precisa de 12 dígitos antes do verificador")
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return str((10 - total % 10) % 10)


def internal_code(sequence: int) -> str:
    if not 1 <= sequence <= MAX_SEQUENCE:
        raise ValueError("sequência fora da faixa do código interno")
    body = f"{PREFIX}{sequence:010d}"
    return body + ean13_check_digit(body)


def is_internal_code(code: str) -> bool:
    return bool(_FORMAT.match(code)) and ean13_check_digit(code[:12]) == code[12]
