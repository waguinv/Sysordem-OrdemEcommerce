"""Regras puras do romaneio (FUL-001 parte B, ADR-0031)."""

import uuid

from sysordem_api.fulfillment.dispatch import PACKAGE_CODE, missing_volumes
from sysordem_api.fulfillment.schemas import ManifestOrderOut


def _linha(numero: int, total: int, lidos: list[int]) -> ManifestOrderOut:
    return ManifestOrderOut(
        order_id=uuid.uuid4(),
        order_number=numero,
        customer_name=None,
        packages_total=total,
        packages_scanned=lidos,
        complete=len(lidos) == total,
    )


def test_codigo_do_volume() -> None:
    assert PACKAGE_CODE.match("1042-2") is not None
    for errado in ("1042", "1042-", "-2", "1042-2-1", "a-1", "1042-123"):
        assert PACKAGE_CODE.match(errado) is None


def test_volumes_que_faltam() -> None:
    linhas = [_linha(10, 3, [1, 3]), _linha(11, 1, [1]), _linha(12, 2, [])]
    assert missing_volumes(linhas) == [
        {"order_number": 10, "faltando": [2]},
        {"order_number": 12, "faltando": [1, 2]},
    ]
    assert missing_volumes([_linha(11, 1, [1])]) == []
