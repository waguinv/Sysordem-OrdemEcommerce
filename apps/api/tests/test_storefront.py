"""Loja pública (WEB-001, ADR-0044) contra Postgres: vitrine, produto, sacola, imagens,
empresa suspensa e isolamento entre lojas.

Cenário do conftest: ana (dona de A, `atelie-a`), bia (administradora de A),
dani (dona de B, `brecho-b`). `client` é um visitante sem login (com o cabeçalho CSRF).
"""

import io
import uuid
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine, text

from sysordem_api import storage

pytestmark = pytest.mark.integration

LA = "/api/v1/storefront/atelie-a"
LB = "/api/v1/storefront/brecho-b"
A = "/api/v1/catalog/attributes"
P = "/api/v1/products"


class MemoryStorage:
    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        self.files[key] = (data, content_type)

    async def get(self, key: str) -> bytes:
        if key not in self.files:
            raise storage.StorageNotFound(key)
        return self.files[key][0]


@pytest.fixture(autouse=True)
def mem(monkeypatch: pytest.MonkeyPatch) -> MemoryStorage:
    found = MemoryStorage()
    monkeypatch.setattr(storage, "build", lambda cfg: found)
    return found


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code, r.text


def _entrada(c: TestClient, *itens: tuple[str, str]) -> None:
    body = {"type": "entrada", "items": [{"variant_id": v, "quantity": q} for v, q in itens]}
    r = c.post("/api/v1/stock/movements", json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    _ok(r, 201)


@pytest.fixture
def catalogo(cenario: Cenario) -> dict[str, Any]:
    """Na loja A: Camiseta (grade Tamanho P/M x Cor Azul/Preto, 59,90; só P-Azul com 3 e
    M-Preto com 1 em estoque), Boné (20,00, sem estoque), Meia inativa. Na loja B: Vestido."""
    bia = cenario.bia
    tam = _ok(bia.post(A, json={"name": "Tamanho", "values": [{"value": v} for v in "PMG"]}), 201)
    cor = _ok(
        bia.post(
            A,
            json={
                "name": "Cor",
                "values": [{"value": "Azul", "swatch": "#1565c0"}, {"value": "Preto"}],
            },
        ),
        201,
    )
    vt = {v["value"]: v["id"] for v in tam["values"]}
    vc = {v["value"]: v["id"] for v in cor["values"]}
    cat = _ok(bia.post("/api/v1/catalog/categories", json={"name": "Camisetas"}), 201)
    cam = _ok(
        bia.post(
            P,
            json={
                "name": "Camiseta Básica",
                "description": "Algodão penteado",
                "price": "59.90",
                "cost": "22.00",
                "category_id": cat["id"],
                "grade": [
                    {"attribute_id": tam["id"], "value_ids": [vt["M"], vt["P"]]},
                    {"attribute_id": cor["id"], "value_ids": [vc["Preto"], vc["Azul"]]},
                ],
            },
        ),
        201,
    )
    nome = {
        tuple(o["value"] for o in v["options"]): v["id"]  # ("P", "Azul") -> id
        for v in cam["variants"]
    }
    bone = _ok(bia.post(P, json={"name": "Boné", "price": "20.00"}), 201)
    meia = _ok(bia.post(P, json={"name": "Meia", "price": "9.90"}), 201)
    _ok(bia.patch(f"{P}/{meia['id']}", json={"status": "inativo"}))
    _entrada(bia, (nome[("P", "Azul")], "3"), (nome[("M", "Preto")], "1"))
    vestido = _ok(cenario.dani.post(P, json={"name": "Vestido", "price": "120.00"}), 201)
    _entrada(cenario.dani, (vestido["variants"][0]["id"], "5"))
    return {
        "cam": cam,
        "var": nome,
        "bone": bone,
        "meia": meia,
        "vestido": vestido,
        "cat": cat,
    }


# ---------- a loja ----------


def test_dados_da_loja_e_endereco_inexistente(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any]
) -> None:
    r = client.get(LA)
    loja = _ok(r)
    assert r.headers["cache-control"] == "public, max-age=60"
    assert loja["slug"] == "atelie-a" and loja["name"] == "Ateliê A"
    assert loja["brand"]["version"] is None  # tema padrão, nada publicado
    assert loja["categories"] == [{"id": catalogo["cat"]["id"], "name": "Camisetas"}]
    assert _ok(client.get(LB))["name"] == "Brechó B"
    _erro(client.get("/api/v1/storefront/nao-existe"), 404, "loja_nao_encontrada")
    assert client.get("/api/v1/storefront/A_B").status_code == 422


def test_empresa_suspensa_sai_do_ar_e_bloqueada_continua(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any], sync_engine: Engine
) -> None:
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE tenants SET blocked_by_central = true WHERE id = :t"), {"t": cenario.a}
        )
    assert _ok(client.get(f"{LA}/products"))["items"]  # cobrança bloqueada: segue vendendo
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE tenants SET status = 'SUSPENDED' WHERE id = :t"), {"t": cenario.a}
        )
    _erro(client.get(LA), 404, "loja_nao_encontrada")
    _erro(client.get(f"{LA}/products"), 404, "loja_nao_encontrada")
    code = catalogo["cam"]["code"]
    _erro(client.get(f"{LA}/products/{code}"), 404, "loja_nao_encontrada")
    body = {"items": [{"variant_id": catalogo["var"][("P", "Azul")], "quantity": 1}]}
    _erro(client.post(f"{LA}/cart/quote", json=body), 404, "loja_nao_encontrada")
    assert _ok(client.get(LB))["name"] == "Brechó B"


# ---------- vitrine ----------


def test_vitrine_so_mostra_o_que_esta_a_venda(client: TestClient, catalogo: dict[str, Any]) -> None:
    r = client.get(f"{LA}/products")
    page = _ok(r)
    assert r.headers["cache-control"] == "public, max-age=60"
    assert [p["name"] for p in page["items"]] == ["Boné", "Camiseta Básica"]  # sem a Meia
    cam = page["items"][1]
    assert cam["code"] == catalogo["cam"]["code"]
    assert (cam["price_from"], cam["price_to"], cam["available"]) == ("59.90", "59.90", True)
    assert cam["swatches"] == [{"value": "Azul", "swatch": "#1565c0"}]
    assert page["items"][0]["available"] is False  # boné sem estoque aparece, esgotado
    texto = r.text.lower()
    for proibido in ('"cost"', '"sku"', "22.00", '"on_hand"'):
        assert proibido not in texto
    assert page["next_cursor"] is None


def test_busca_categoria_e_paginas(client: TestClient, catalogo: dict[str, Any]) -> None:
    so = _ok(client.get(f"{LA}/products", params={"q": "algodão"}))
    assert [p["name"] for p in so["items"]] == ["Camiseta Básica"]  # achou pela descrição
    assert _ok(client.get(f"{LA}/products", params={"q": "100%_"}))["items"] == []
    cat = _ok(client.get(f"{LA}/products", params={"category_id": catalogo["cat"]["id"]}))
    assert [p["name"] for p in cat["items"]] == ["Camiseta Básica"]

    p1 = _ok(client.get(f"{LA}/products", params={"limit": 1}))
    assert [p["name"] for p in p1["items"]] == ["Boné"] and p1["next_cursor"]
    p2 = _ok(client.get(f"{LA}/products", params={"limit": 1, "cursor": p1["next_cursor"]}))
    assert [p["name"] for p in p2["items"]] == ["Camiseta Básica"] and p2["next_cursor"] is None
    _erro(client.get(f"{LA}/products", params={"cursor": "lixo"}), 422, "cursor_invalido")


def test_uma_loja_nunca_mostra_produto_da_outra(
    client: TestClient, catalogo: dict[str, Any]
) -> None:
    assert [p["name"] for p in _ok(client.get(f"{LB}/products"))["items"]] == ["Vestido"]
    assert "Vestido" not in client.get(f"{LA}/products", params={"q": "Vestido"}).text
    # O mesmo código numérico existe nas duas lojas: cada uma devolve o seu produto.
    vestido = catalogo["vestido"]["code"]
    found = client.get(f"{LA}/products/{vestido}")
    if found.status_code == 200:
        assert found.json()["name"] != "Vestido"
    else:
        _erro(found, 404, "produto_nao_encontrado")
    # Categoria de A no filtro de B: nada.
    vazio = client.get(f"{LB}/products", params={"category_id": catalogo["cat"]["id"]})
    assert _ok(vazio)["items"] == []


# ---------- produto ----------


def test_pagina_do_produto_com_grade(client: TestClient, catalogo: dict[str, Any]) -> None:
    code = catalogo["cam"]["code"]
    r = client.get(f"{LA}/products/{code}")
    p = _ok(r)
    assert r.headers["cache-control"] == "public, max-age=60"
    assert (p["name"], p["description"], p["category_name"]) == (
        "Camiseta Básica",
        "Algodão penteado",
        "Camisetas",
    )
    # Ordem do atributo e dos valores pela grade (P antes de M; Azul antes de Preto), sem o G.
    assert [(g["attribute"], [v["value"] for v in g["values"]]) for g in p["options"]] == [
        ("Tamanho", ["P", "M"]),
        ("Cor", ["Azul", "Preto"]),
    ]
    disponiveis = {v["id"] for v in p["variants"] if v["available"]}
    assert disponiveis == {catalogo["var"][("P", "Azul")], catalogo["var"][("M", "Preto")]}
    assert len(p["variants"]) == 4 and all(len(v["options"]) == 2 for v in p["variants"])
    for proibido in ('"cost"', '"sku"', '"barcode"', "22.00"):
        assert proibido not in r.text

    _erro(client.get(f"{LA}/products/{catalogo['meia']['code']}"), 404, "produto_nao_encontrado")
    _erro(client.get(f"{LA}/products/999999"), 404, "produto_nao_encontrado")


def test_variante_inativa_some_da_pagina(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any]
) -> None:
    cam = catalogo["cam"]
    variante = catalogo["var"][("M", "Preto")]
    _ok(cenario.bia.patch(f"{P}/{cam['id']}/variants/{variante}", json={"status": "inativo"}))
    p = _ok(client.get(f"{LA}/products/{cam['code']}"))
    assert variante not in {v["id"] for v in p["variants"]}
    assert [len(g["values"]) for g in p["options"]] == [2, 2]  # P-Preto e M-Azul ainda existem


# ---------- sacola ----------


def _sacola(c: TestClient, url: str, *itens: tuple[str, int], **kw: Any) -> httpx.Response:
    body = {"items": [{"variant_id": v, "quantity": q} for v, q in itens]}
    r: httpx.Response = c.post(f"{url}/cart/quote", json=body, **kw)
    return r


def test_sacola_confere_preco_e_estoque(client: TestClient, catalogo: dict[str, Any]) -> None:
    var = catalogo["var"]
    r = _sacola(
        client,
        LA,
        (var[("P", "Azul")], 2),
        (var[("M", "Preto")], 5),  # só há 1
        (catalogo["bone"]["variants"][0]["id"], 1),  # esgotado
        (catalogo["vestido"]["variants"][0]["id"], 1),  # de outra loja
        (catalogo["meia"]["variants"][0]["id"], 1),  # inativo
        (str(uuid.uuid4()), 1),  # inexistente
    )
    q = _ok(r)
    status = [(i["status"], i["quantity"], i["max_quantity"]) for i in q["items"]]
    assert status == [
        ("ok", 2, None),
        ("ajustado", 1, 1),
        ("indisponivel", 0, None),
        ("indisponivel", 0, None),
        ("indisponivel", 0, None),
        ("indisponivel", 0, None),
    ]
    primeira = q["items"][0]
    assert (primeira["unit_price"], primeira["line_total"]) == ("59.90", "119.80")
    assert primeira["product_name"] == "Camiseta Básica"
    assert primeira["options"] == [
        {"attribute": "Tamanho", "value": "P"},
        {"attribute": "Cor", "value": "Azul"},
    ]
    assert q["items"][3]["product_name"] is None  # nada da outra loja vaza
    assert (q["subtotal"], q["item_count"], q["changed"]) == ("179.70", 3, True)

    tudo_ok = _ok(_sacola(client, LA, (var[("P", "Azul")], 1)))
    assert tudo_ok["changed"] is False and tudo_ok["subtotal"] == "59.90"


def test_sacola_usa_o_atacado_do_servidor(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any]
) -> None:
    bia, var = cenario.bia, catalogo["var"]
    _entrada(bia, (var[("P", "Azul")], "20"))
    lista = _ok(bia.get("/api/v1/price-lists"))[0]
    items = [{"variant_id": var[("P", "Azul")], "price": "45.00"}]
    _ok(bia.put(f"/api/v1/price-lists/{lista['id']}/items", json={"items": items}))
    _ok(
        bia.patch(f"/api/v1/price-lists/{lista['id']}", json={"status": "ativa", "min_quantity": 6})
    )

    poucas = _ok(_sacola(client, LA, (var[("P", "Azul")], 2)))["items"][0]
    assert (poucas["unit_price"], poucas["wholesale"]) == ("59.90", False)
    muitas = _ok(_sacola(client, LA, (var[("P", "Azul")], 6)))["items"][0]
    assert (muitas["unit_price"], muitas["line_total"], muitas["wholesale"]) == (
        "45.00",
        "270.00",
        True,
    )


def test_sacola_recusa_sem_csrf_e_preco_enviado(
    client: TestClient, catalogo: dict[str, Any]
) -> None:
    v = catalogo["var"][("P", "Azul")]
    _erro(_sacola(client, LA, (v, 1), headers={"X-Requested-With": ""}), 403, "csrf")
    body = {"items": [{"variant_id": v, "quantity": 1, "price": "0.01"}]}
    preco = _ok(client.post(f"{LA}/cart/quote", json=body))["items"][0]["unit_price"]
    assert preco == "59.90"  # o preço do navegador é ignorado
    assert client.post(f"{LA}/cart/quote", json={"items": []}).status_code == 422


# ---------- imagens ----------


CORES = {"display_name": "Ateliê", "color_primary": "#1b5e20", "color_secondary": "#00a888"}


def _png(w: int, h: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), (0, 168, 136)).save(out, "PNG")
    return out.getvalue()


def test_imagem_so_da_marca_publicada(client: TestClient, cenario: Cenario) -> None:
    ana = cenario.ana
    r = ana.post(
        "/api/v1/brand/assets?kind=logo_light",
        content=_png(300, 100),
        headers={"Content-Type": "image/png"},
    )
    logo = _ok(r, 201)
    _ok(ana.put("/api/v1/brand/draft", json=CORES | {"logo_light_id": logo["id"]}))
    # Só no rascunho: a loja não mostra.
    _erro(client.get(f"{LA}/assets/{logo['id']}"), 404, "imagem_nao_encontrada")
    assert _ok(client.get(LA))["brand"]["logo_light_url"] is None

    _ok(ana.post("/api/v1/brand/publish"), 201)
    marca = _ok(client.get(LA))["brand"]
    assert marca["display_name"] == "Ateliê"
    assert marca["logo_light_url"] == f"{LA}/assets/{logo['id']}"
    img = client.get(marca["logo_light_url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert img.headers["cache-control"] == "public, max-age=31536000, immutable"
    # A imagem de A pelo endereço de B: não existe.
    _erro(client.get(f"{LB}/assets/{logo['id']}"), 404, "imagem_nao_encontrada")

    # Trocou o logo e publicou: o antigo sai da loja.
    novo = _ok(
        ana.post(
            "/api/v1/brand/assets?kind=logo_light",
            content=_png(310, 100),
            headers={"Content-Type": "image/png"},
        ),
        201,
    )
    _ok(ana.put("/api/v1/brand/draft", json=CORES | {"logo_light_id": novo["id"]}))
    _ok(ana.post("/api/v1/brand/publish"), 201)
    _erro(client.get(f"{LA}/assets/{logo['id']}"), 404, "imagem_nao_encontrada")
    assert client.get(f"{LA}/assets/{novo['id']}").status_code == 200
