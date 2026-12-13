"""Contrato do catálogo sem banco: validações de entrada e modelos de segmento (CAT-001)."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from sysordem_api.catalog.schemas import (
    AttributeCreate,
    AttributeValueIn,
    ProductCreate,
    VariantOut,
    VariantUpdate,
    gtin_valido,
)
from sysordem_api.catalog.templates import TEMPLATES


@pytest.mark.parametrize(
    "code", ["7891000315507", "96385074", "036000291452", "17891000315504", "4006381333931"]
)
def test_gtin_valido(code: str) -> None:
    assert gtin_valido(code)


@pytest.mark.parametrize(
    "code", ["7891000315508", "1234567", "789100031550A", "", "123456789012345", "96385075"]
)
def test_gtin_invalido(code: str) -> None:
    assert not gtin_valido(code)


def test_codigo_de_barras_invalido_e_recusado() -> None:
    with pytest.raises(ValidationError):
        VariantUpdate(barcode="7891000315508")
    assert VariantUpdate(barcode=None).barcode is None


def test_valores_repetidos_sem_diferenciar_maiusculas() -> None:
    with pytest.raises(ValidationError):
        AttributeCreate(
            name="Cor", values=[AttributeValueIn(value="Azul"), AttributeValueIn(value="azul")]
        )


def test_nomes_sao_normalizados() -> None:
    attr = AttributeCreate(name="  Tamanho   da peça ", values=[AttributeValueIn(value=" P ")])
    assert attr.name == "Tamanho da peça" and attr.values[0].value == "P"
    with pytest.raises(ValidationError):
        AttributeValueIn(value="   ")


def test_amostra_de_cor_precisa_ser_hex() -> None:
    with pytest.raises(ValidationError):
        AttributeValueIn(value="Azul", swatch="azul")


def test_dinheiro_sem_float_e_sem_negativo() -> None:
    p = ProductCreate(name="Camiseta", price="59.9")  # type: ignore[arg-type]
    assert p.price == Decimal("59.90")
    for errado in ("-1", "1.999", "10000000000.00", 59.9, 59):
        with pytest.raises(ValidationError):
            ProductCreate(name="Camiseta", price=errado)  # type: ignore[arg-type]


def test_dinheiro_sai_como_string_no_json() -> None:
    v = VariantOut.model_validate(
        {
            "id": "00000000-0000-0000-0000-000000000001",
            "sku": "1-P",
            "barcode": None,
            "internal_code": "2000000000015",
            "options": [],
            "price": Decimal("59.90"),
            "cost": None,
            "status": "ativo",
        }
    )
    assert '"price":"59.90"' in v.model_dump_json()


def test_no_maximo_tres_atributos_na_grade() -> None:
    sel = {
        "attribute_id": "00000000-0000-0000-0000-000000000001",
        "value_ids": ["00000000-0000-0000-0000-000000000002"],
    }
    with pytest.raises(ValidationError):
        ProductCreate.model_validate({"name": "Camiseta", "price": "1.00", "grade": [sel] * 4})


def test_modelo_vestuario_consistente() -> None:
    v = TEMPLATES["vestuario"]
    nomes = [a.name for a in v.attributes]
    assert nomes == ["Tamanho", "Numeração", "Cor"]
    for attr in v.attributes:
        valores = [x.value.casefold() for x in attr.values]
        assert len(valores) == len(set(valores)), attr.name
        AttributeCreate(  # cabe nos limites do próprio contrato
            name=attr.name,
            values=[AttributeValueIn(value=x.value, swatch=x.swatch) for x in attr.values],
        )
    assert v.attributes[1].values[0].value == "34"
    assert all(x.swatch for x in v.attributes[2].values)
    assert len(set(c.casefold() for c in v.categories)) == len(v.categories)


# ---------- funções puras do serviço ----------


def test_trecho_do_sku() -> None:
    from sysordem_api.catalog.service import sku_part

    assert sku_part("Azul-marinho") == "AZULMARI"
    assert sku_part("Açaí") == "ACAI"
    assert sku_part("GG") == "GG"
    assert sku_part("★") == ""


def test_chave_da_combinacao_independe_da_ordem() -> None:
    import uuid

    from sysordem_api.catalog.service import option_key

    a, b = uuid.uuid4(), uuid.uuid4()
    assert option_key([a, b]) == option_key([b, a])
    assert option_key([]) == ""


def test_cursor_ida_e_volta_e_lixo() -> None:
    import uuid

    from sysordem_api.catalog.service import CatalogError, _decode_cursor, _encode_cursor

    pid = uuid.uuid4()
    assert _decode_cursor(_encode_cursor("calça reta", pid)) == ("calça reta", pid)
    for lixo in ("lixo", "", "W10", "eyJ4IjoxfQ"):
        with pytest.raises(CatalogError, match="cursor_invalido"):
            _decode_cursor(lixo)


def test_codigo_interno_e_ean13_com_prefixo_20() -> None:
    from sysordem_api.catalog import codes
    from sysordem_api.catalog.schemas import gtin_valido

    assert codes.internal_code(1) == "2000000000015"
    assert codes.internal_code(codes.MAX_SEQUENCE) == "2099999999998"
    for n in (1, 7, 42, 123456, codes.MAX_SEQUENCE):
        code = codes.internal_code(n)
        assert len(code) == 13 and code.startswith("20")
        assert gtin_valido(code)  # qualquer leitor de EAN-13 aceita
        assert codes.is_internal_code(code)
    assert codes.ean13_check_digit("789100031550") == "7"
    assert not codes.is_internal_code("2000000000016")  # verificador errado
    assert not codes.is_internal_code("7891000315507")  # EAN de fabricante
    for fora in (0, -1, codes.MAX_SEQUENCE + 1):
        with pytest.raises(ValueError, match="fora da faixa"):
            codes.internal_code(fora)
