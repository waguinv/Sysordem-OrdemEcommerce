"""CPF, CNPJ (numérico e alfanumérico), telefone e CEP: normalização, validação e máscara.

O CNPJ alfanumérico (IN RFB 2.229/2024, novas inscrições a partir de julho de 2026) tem 12
posições de letras maiúsculas ou dígitos e 2 dígitos verificadores. O cálculo é o mesmo do
numérico, com o valor de cada caractere igual ao seu código ASCII menos 48 (dígito 0 a 9,
letra A=17 … Z=42). Assim o CNPJ só numérico continua válido pela mesma regra.
"""

import re

_SEPARATORS = re.compile(r"[\s./-]")
_CNPJ = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")
_CNPJ_W1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CNPJ_W2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


def normalize_document(raw: str) -> str:
    """Tira pontos, barras, hífens e espaços; letras em maiúscula."""
    return _SEPARATORS.sub("", raw).upper()


def _dv(values: list[int], weights: tuple[int, ...]) -> int:
    rest = sum(v * w for v, w in zip(values, weights, strict=True)) % 11
    return 0 if rest < 2 else 11 - rest


def cpf_valido(doc: str) -> bool:
    if len(doc) != 11 or not doc.isdigit() or len(set(doc)) == 1:
        return False
    nums = [int(c) for c in doc]
    d1 = _dv(nums[:9], tuple(range(10, 1, -1)))
    d2 = _dv(nums[:10], tuple(range(11, 1, -1)))
    return nums[9] == d1 and nums[10] == d2


def cnpj_valido(doc: str) -> bool:
    if not _CNPJ.match(doc) or len(set(doc)) == 1:
        return False
    vals = [ord(c) - 48 for c in doc]
    return vals[12] == _dv(vals[:12], _CNPJ_W1) and vals[13] == _dv(vals[:13], _CNPJ_W2)


def mask_cpf(doc: str) -> str:
    """Mostra só os dígitos do meio: ***.456.789-**."""
    return f"***.{doc[3:6]}.{doc[6:9]}-**"


def format_document(doc: str) -> str:
    if len(doc) == 11:
        return f"{doc[:3]}.{doc[3:6]}.{doc[6:9]}-{doc[9:]}"
    return f"{doc[:2]}.{doc[2:5]}.{doc[5:8]}/{doc[8:12]}-{doc[12:]}"


def normalize_phone(raw: str) -> str | None:
    """Só dígitos, com DDD (10 ou 11 dígitos); aceita o +55 na frente. `None` se inválido."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) in (12, 13) and digits.startswith("55"):
        digits = digits[2:]
    if len(digits) not in (10, 11) or digits[0] == "0":
        return None
    return digits


def normalize_zip(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw)
    return digits if len(digits) == 8 else None
