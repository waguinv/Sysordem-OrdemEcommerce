"""Documentos e formatos de clientes e fornecedores (ADR-0021), sem banco."""

import uuid

import pytest
from pydantic import ValidationError

from sysordem_api.parties.documents import (
    cnpj_valido,
    cpf_valido,
    format_document,
    mask_cpf,
    normalize_document,
    normalize_phone,
    normalize_zip,
)
from sysordem_api.parties.schemas import CustomerCreate, CustomerUpdate, SupplierCreate
from sysordem_api.pricing.schemas import QuoteIn

ENDERECO = {
    "zip_code": "01310-100",
    "street": "Av. Paulista",
    "number": "1000",
    "district": "Bela Vista",
    "city": "São Paulo",
    "state": "SP",
}


@pytest.mark.parametrize("doc", ["529.982.247-25", "52998224725", "111.444.777-35"])
def test_cpf_valido(doc: str) -> None:
    assert cpf_valido(normalize_document(doc))


@pytest.mark.parametrize("doc", ["529.982.247-24", "111.111.111-11", "1234567890", "5299822472A"])
def test_cpf_invalido(doc: str) -> None:
    assert not cpf_valido(normalize_document(doc))


@pytest.mark.parametrize(
    "doc",
    [
        "11.222.333/0001-81",  # numérico
        "12.ABC.345/01DE-35",  # exemplo da Receita para o alfanumérico
        "12abc34501de35",  # minúscula vira maiúscula
    ],
)
def test_cnpj_valido(doc: str) -> None:
    assert cnpj_valido(normalize_document(doc))


@pytest.mark.parametrize(
    "doc", ["11.222.333/0001-82", "12.ABC.345/01DE-36", "00000000000000", "12ABC34501DEAB"]
)
def test_cnpj_invalido(doc: str) -> None:
    assert not cnpj_valido(normalize_document(doc))


def test_mascara_e_formato() -> None:
    assert mask_cpf("52998224725") == "***.982.247-**"
    assert format_document("52998224725") == "529.982.247-25"
    assert format_document("12ABC34501DE35") == "12.ABC.345/01DE-35"


@pytest.mark.parametrize(
    ("raw", "esperado"),
    [
        ("(11) 98765-4321", "11987654321"),
        ("+55 11 98765-4321", "11987654321"),
        ("11 3333-4444", "1133334444"),
        ("98765-4321", None),  # sem DDD
        ("011987654321", None),
    ],
)
def test_telefone(raw: str, esperado: str | None) -> None:
    assert normalize_phone(raw) == esperado


def test_cep() -> None:
    assert normalize_zip("01310-100") == "01310100"
    assert normalize_zip("1310-100") is None


def test_cliente_minimo_e_normalizado() -> None:
    c = CustomerCreate.model_validate(
        {
            "name": "  Ana   Souza ",
            "document": "529.982.247-25",
            "phone": "(11) 98765-4321",
            "addresses": [ENDERECO],
        }
    )
    assert (c.kind, c.name, c.document, c.phone) == (
        "pf",
        "Ana Souza",
        "52998224725",
        "11987654321",
    )
    assert c.addresses[0].zip_code == "01310100"
    assert CustomerCreate.model_validate({"name": "Bia"}).document is None


@pytest.mark.parametrize(
    "corpo",
    [
        {"name": "A"},
        {"name": "Ana", "document": "529.982.247-24"},
        {"name": "Ana", "document": "11.222.333/0001-81"},  # CNPJ em pessoa física
        {"name": "Loja", "kind": "pj", "document": "529.982.247-25"},  # CPF em jurídica
        {"name": "Ana", "trade_name": "Ana Modas"},  # fantasia só PJ
        {"name": "Ana", "phone": "4321"},
        {"name": "Ana", "email": "ana@"},
        {"name": "Ana", "addresses": [ENDERECO | {"zip_code": "123"}]},
        {"name": "Ana", "addresses": [ENDERECO | {"state": "XX"}]},
        {"name": "Ana", "addresses": [ENDERECO | {"is_default": True}] * 2},
        {"name": "Ana", "addresses": [ENDERECO] * 6},
    ],
)
def test_cliente_invalido(corpo: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        CustomerCreate.model_validate(corpo)


def test_alteracao_parcial_e_nulos() -> None:
    u = CustomerUpdate.model_validate({"email": None, "notes": None})
    assert u.model_fields_set == {"email", "notes"}
    for campo in ("name", "status", "accepts_marketing", "addresses"):
        with pytest.raises(ValidationError):
            CustomerUpdate.model_validate({campo: None})


def test_fornecedor_padrao_pj() -> None:
    s = SupplierCreate.model_validate({"name": "Malharia X", "document": "12.ABC.345/01DE-35"})
    assert (s.kind, s.document) == ("pj", "12ABC34501DE35")
    with pytest.raises(ValidationError):
        SupplierCreate.model_validate({"name": "Malharia X", "document": "11.222.333/0001-82"})


def test_calculo_aceita_lista_ou_cliente_nao_os_dois() -> None:
    item = {"variant_id": str(uuid.uuid4()), "quantity": "1"}
    QuoteIn.model_validate({"items": [item], "customer_id": str(uuid.uuid4())})
    with pytest.raises(ValidationError):
        QuoteIn.model_validate(
            {"items": [item], "customer_id": str(uuid.uuid4()), "price_list_id": str(uuid.uuid4())}
        )
