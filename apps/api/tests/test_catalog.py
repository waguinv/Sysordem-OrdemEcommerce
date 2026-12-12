"""Catálogo com grade (CAT-001, ADR-0018) contra Postgres real.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration

A = "/api/v1/catalog/attributes"
C = "/api/v1/catalog/categories"
P = "/api/v1/products"
EAN = "7891000315507"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


def _atributo(c: TestClient, nome: str, *valores: str) -> dict[str, Any]:
    body = {"name": nome, "values": [{"value": v} for v in valores]}
    return _ok(c.post(A, json=body), 201)  # type: ignore[no-any-return]


def _ids(attr: dict[str, Any], *valores: str) -> list[str]:
    by = {v["value"]: v["id"] for v in attr["values"]}
    return [by[v] for v in valores]


@pytest.fixture
def grade(cenario: Cenario) -> dict[str, dict[str, Any]]:
    return {
        "tam": _atributo(cenario.bia, "Tamanho", "P", "M", "G", "GG"),
        "cor": _atributo(cenario.bia, "Cor", "Azul", "Preto"),
    }


def _camiseta(c: TestClient, g: dict[str, dict[str, Any]], **kw: Any) -> dict[str, Any]:
    body = {
        "name": "Camiseta Básica",
        "price": "59.90",
        "cost": "22.00",
        "grade": [
            {"attribute_id": g["tam"]["id"], "value_ids": _ids(g["tam"], "P", "M", "G")},
            {"attribute_id": g["cor"]["id"], "value_ids": _ids(g["cor"], "Azul", "Preto")},
        ],
    } | kw
    return _ok(c.post(P, json=body), 201)  # type: ignore[no-any-return]


def _auditoria(engine: Engine, tenant: str, acao: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT entity_id, changes, actor_user_id::text AS actor FROM audit_log"
                " WHERE tenant_id = :t AND action = :a ORDER BY occurred_at"
            ),
            {"t": tenant, "a": acao},
        )
        return [dict(r._mapping) for r in rows]


# ---------- permissões ----------


def test_equipe_so_consulta_e_nao_ve_custo(
    cenario: Cenario, grade: dict[str, dict[str, Any]]
) -> None:
    prod = _camiseta(cenario.bia, grade)
    caio = cenario.caio
    assert len(_ok(caio.get(A))) == 2
    visto = _ok(caio.get(f"{P}/{prod['id']}"))
    assert {v["cost"] for v in visto["variants"]} == {None}
    assert {v["price"] for v in visto["variants"]} == {"59.90"}
    assert _ok(cenario.bia.get(f"{P}/{prod['id']}"))["variants"][0]["cost"] == "22.00"
    variante = prod["variants"][0]["id"]
    for r in (
        caio.post(A, json={"name": "Voltagem", "values": [{"value": "110V"}]}),
        caio.post(C, json={"name": "Saias"}),
        caio.post("/api/v1/catalog/segment-templates/vestuario/apply"),
        caio.post(P, json={"name": "Boné", "price": "10.00"}),
        caio.patch(f"{P}/{prod['id']}", json={"status": "inativo"}),
        caio.patch(f"{P}/{prod['id']}/variants/{variante}", json={"price": "0.01"}),
    ):
        _erro(r, 403, "sem_permissao")


def test_sem_empresa_ativa(
    entrar: Callable[..., TestClient], make_user: Callable[..., str]
) -> None:
    make_user("eva@exemplo.com")
    _erro(entrar("eva@exemplo.com").get(P), 409, "sem_empresa_ativa")


# ---------- atributos, categorias e modelos ----------


def test_atributos_e_valores(cenario: Cenario) -> None:
    bia = cenario.bia
    cor = _atributo(bia, "Cor", "Azul")
    _erro(bia.post(A, json={"name": "cor", "values": [{"value": "x"}]}), 409, "atributo_ja_existe")
    url = f"{A}/{cor['id']}/values"
    cor = _ok(bia.post(url, json={"values": [{"value": "Preto", "swatch": "#000000"}]}))
    assert [(v["value"], v["position"]) for v in cor["values"]] == [("Azul", 0), ("Preto", 1)]
    _erro(bia.post(url, json={"values": [{"value": "AZUL"}]}), 409, "valor_ja_existe")
    preto = cor["values"][1]["id"]
    cor = _ok(bia.patch(f"{url}/{preto}", json={"swatch": None}))
    assert cor["values"][1]["swatch"] is None and cor["values"][1]["value"] == "Preto"
    cor = _ok(bia.patch(f"{A}/{cor['id']}", json={"name": "Cores"}))
    assert cor["name"] == "Cores"
    assert bia.delete(f"{url}/{preto}").status_code == 204
    _erro(bia.delete(f"{url}/{preto}"), 404, "valor_nao_encontrado")


def test_valor_em_uso_nao_e_apagado(cenario: Cenario, grade: dict[str, dict[str, Any]]) -> None:
    _camiseta(cenario.bia, grade)
    p = _ids(grade["tam"], "P")[0]
    _erro(cenario.bia.delete(f"{A}/{grade['tam']['id']}/values/{p}"), 409, "valor_em_uso")
    gg = _ids(grade["tam"], "GG")[0]
    assert cenario.bia.delete(f"{A}/{grade['tam']['id']}/values/{gg}").status_code == 204


def test_categorias(cenario: Cenario) -> None:
    bia = cenario.bia
    saias = _ok(bia.post(C, json={"name": "Saias"}), 201)
    _erro(bia.post(C, json={"name": "SAIAS"}), 409, "categoria_ja_existe")
    assert _ok(bia.patch(f"{C}/{saias['id']}", json={"name": "Saias longas"}))["name"] == (
        "Saias longas"
    )
    assert [c["name"] for c in _ok(cenario.caio.get(C))] == ["Saias longas"]


def test_modelo_vestuario_aplicado_duas_vezes(cenario: Cenario) -> None:
    bia = cenario.bia
    assert [t["code"] for t in _ok(bia.get("/api/v1/catalog/segment-templates"))] == ["vestuario"]
    _atributo(bia, "cor", "Azul", "Lilás")  # já existia, com outra grafia
    url = "/api/v1/catalog/segment-templates/vestuario/apply"
    primeira = _ok(bia.post(url))
    segunda = _ok(bia.post(url))
    assert primeira == segunda
    nomes = {a["name"]: [v["value"] for v in a["values"]] for a in segunda["attributes"]}
    assert set(nomes) == {"cor", "Numeração", "Tamanho"}
    assert nomes["cor"][:2] == ["Azul", "Lilás"] and "Preto" in nomes["cor"]
    assert nomes["cor"].count("Azul") == 1
    assert nomes["Tamanho"] == ["PP", "P", "M", "G", "GG", "XG", "XGG"]
    assert len(segunda["categories"]) == 10
    _erro(bia.post("/api/v1/catalog/segment-templates/padaria/apply"), 404, "modelo_nao_encontrado")


# ---------- produtos e grade ----------


def test_criar_produto_gera_grade_e_sku(
    cenario: Cenario, grade: dict[str, dict[str, Any]], sync_engine: Engine
) -> None:
    prod = _camiseta(cenario.bia, grade)
    assert prod["code"] == 1 and prod["status"] == "ativo" and prod["unit"] == "un"
    assert [a["name"] for a in prod["attributes"]] == ["Tamanho", "Cor"]
    assert [v["sku"] for v in prod["variants"]] == [
        "1-P-AZUL",
        "1-P-PRETO",
        "1-M-AZUL",
        "1-M-PRETO",
        "1-G-AZUL",
        "1-G-PRETO",
    ]
    v0 = prod["variants"][0]
    assert [o["value"] for o in v0["options"]] == ["P", "Azul"]
    assert (v0["price"], v0["cost"], v0["barcode"], v0["status"]) == (
        "59.90",
        "22.00",
        None,
        "ativo",
    )
    (reg,) = _auditoria(sync_engine, cenario.a, "produto.criado")
    assert reg["changes"] == {"code": 1, "name": "Camiseta Básica", "variants": 6, "price": "59.90"}
    assert reg["actor"] == cenario.ids["bia"]


def test_produto_sem_grade_tem_uma_variante(cenario: Cenario) -> None:
    bone = _ok(cenario.bia.post(P, json={"name": "Boné", "price": "35"}), 201)
    assert len(bone["variants"]) == 1
    assert bone["variants"][0]["sku"] == "1" and bone["variants"][0]["options"] == []
    assert bone["variants"][0]["price"] == "35.00"


def test_grade_invalida(cenario: Cenario, grade: dict[str, dict[str, Any]]) -> None:
    bia, tam, cor = cenario.bia, grade["tam"], grade["cor"]
    outra = _atributo(cenario.dani, "Tamanho", "P")
    casos = [
        [{"attribute_id": tam["id"], "value_ids": _ids(cor, "Azul")}],  # valor de outro atributo
        [  # atributo repetido
            {"attribute_id": tam["id"], "value_ids": _ids(tam, "P")},
            {"attribute_id": tam["id"], "value_ids": _ids(tam, "M")},
        ],
        [{"attribute_id": outra["id"], "value_ids": _ids(outra, "P")}],  # de outra empresa
        [{"attribute_id": tam["id"], "value_ids": _ids(tam, "P") * 2}],  # valor repetido
    ]
    for g in casos:
        _erro(bia.post(P, json={"name": "Xa", "price": "1.00", "grade": g}), 422, "grade_invalida")
    assert _ok(bia.get(P))["items"] == []


def test_grade_grande_demais(cenario: Cenario) -> None:
    bia = cenario.bia
    muitos = _atributo(bia, "Numero", *(str(n) for n in range(100)))
    tres = _atributo(bia, "Lado", "A", "B", "C")
    g = [
        {"attribute_id": muitos["id"], "value_ids": [v["id"] for v in muitos["values"]]},
        {"attribute_id": tres["id"], "value_ids": [v["id"] for v in tres["values"]]},
    ]
    _erro(bia.post(P, json={"name": "Xa", "price": "1.00", "grade": g}), 422, "grade_grande_demais")


def test_dinheiro_como_numero_e_recusado(cenario: Cenario) -> None:
    _erro(cenario.bia.post(P, json={"name": "Xa", "price": 59.9}), 422, "dados_invalidos")


def test_acrescentar_tamanho(
    cenario: Cenario, grade: dict[str, dict[str, Any]], sync_engine: Engine
) -> None:
    prod = _camiseta(cenario.bia, grade)
    url = f"{P}/{prod['id']}/variants"
    body = {
        "price": "64.90",
        "grade": [
            {"attribute_id": grade["cor"]["id"], "value_ids": _ids(grade["cor"], "Azul", "Preto")},
            {"attribute_id": grade["tam"]["id"], "value_ids": _ids(grade["tam"], "G", "GG")},
        ],
    }
    novo = _ok(cenario.bia.post(url, json=body))
    assert len(novo["variants"]) == 8
    assert [v["sku"] for v in novo["variants"][-2:]] == ["1-GG-AZUL", "1-GG-PRETO"]
    assert novo["variants"][-1]["price"] == "64.90"
    assert len(_ok(cenario.bia.post(url, json=body))["variants"]) == 8  # repetir não duplica
    (reg,) = _auditoria(sync_engine, cenario.a, "produto.variantes_criadas")
    assert reg["changes"]["skus"] == ["1-GG-AZUL", "1-GG-PRETO"]
    so_cor = {"price": "1.00", "grade": body["grade"][:1]}
    _erro(cenario.bia.post(url, json=so_cor), 422, "grade_invalida")


def test_alterar_variante_e_auditar_preco(
    cenario: Cenario, grade: dict[str, dict[str, Any]], sync_engine: Engine
) -> None:
    bia = cenario.bia
    prod = _camiseta(bia, grade)
    v0, v1 = prod["variants"][0]["id"], prod["variants"][1]["id"]
    url = f"{P}/{prod['id']}/variants"
    v = _ok(bia.patch(f"{url}/{v0}", json={"price": "49.90", "barcode": EAN, "sku": "CAM-P-AZ"}))
    assert (v["price"], v["barcode"], v["sku"]) == ("49.90", EAN, "CAM-P-AZ")
    _erro(bia.patch(f"{url}/{v1}", json={"sku": "CAM-P-AZ"}), 409, "sku_em_uso")
    _erro(bia.patch(f"{url}/{v1}", json={"barcode": EAN}), 409, "codigo_barras_em_uso")
    _erro(bia.patch(f"{url}/{v1}", json={"barcode": "7891000315508"}), 422, "dados_invalidos")
    assert _ok(bia.patch(f"{url}/{v0}", json={"barcode": None}))["barcode"] is None
    assert _ok(bia.patch(f"{url}/{v0}", json={"price": "49.90"}))["price"] == "49.90"
    regs = _auditoria(sync_engine, cenario.a, "variante.alterada")
    assert regs[0]["changes"] == {
        "price": {"antes": "59.90", "depois": "49.90"},
        "barcode": {"antes": None, "depois": EAN},
        "sku": {"antes": "1-P-AZUL", "depois": "CAM-P-AZ"},
    }
    assert len(regs) == 2, "mesmo preço de novo não é mudança"
    _erro(bia.patch(f"{url}/{prod['id']}", json={"price": "1.00"}), 404, "variante_nao_encontrada")


def test_codigo_de_barras_e_sku_sao_unicos_so_na_empresa(
    cenario: Cenario, grade: dict[str, dict[str, Any]]
) -> None:
    a = _ok(cenario.bia.post(P, json={"name": "Boné", "price": "10.00"}), 201)
    b = _ok(cenario.dani.post(P, json={"name": "Boné", "price": "12.00"}), 201)
    assert a["variants"][0]["sku"] == b["variants"][0]["sku"] == "1"
    for c, prod in ((cenario.bia, a), (cenario.dani, b)):
        r = c.patch(f"{P}/{prod['id']}/variants/{prod['variants'][0]['id']}", json={"barcode": EAN})
        _ok(r)


def test_alterar_produto(
    cenario: Cenario, grade: dict[str, dict[str, Any]], sync_engine: Engine
) -> None:
    bia = cenario.bia
    prod = _camiseta(bia, grade)
    cat = _ok(bia.post(C, json={"name": "Camisetas"}), 201)
    url = f"{P}/{prod['id']}"
    p = _ok(bia.patch(url, json={"category_id": cat["id"], "status": "inativo", "name": None}))
    assert (p["category"]["name"], p["status"], p["name"]) == ("Camisetas", "inativo", prod["name"])
    assert _ok(bia.patch(url, json={"category_id": None}))["category"] is None
    outra = _ok(cenario.dani.post(C, json={"name": "Dela"}), 201)
    _erro(bia.patch(url, json={"category_id": outra["id"]}), 404, "categoria_nao_encontrada")
    regs = _auditoria(sync_engine, cenario.a, "produto.alterado")
    assert regs[0]["changes"]["status"] == {"antes": "ativo", "depois": "inativo"}
    assert len(regs) == 2


# ---------- lista ----------


def test_lista_paginada_busca_e_filtro(cenario: Cenario) -> None:
    bia = cenario.bia
    for nome in ("Vestido Floral", "bermuda jeans", "Blusa Lisa", "Calça Reta", "Agasalho"):
        _ok(bia.post(P, json={"name": nome, "price": "10.00"}), 201)
    nomes: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = _ok(bia.get(P, params=params))
        nomes += [i["name"] for i in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert nomes == ["Agasalho", "bermuda jeans", "Blusa Lisa", "Calça Reta", "Vestido Floral"]
    assert [i["name"] for i in _ok(bia.get(P, params={"q": "BLUSA"}))["items"]] == ["Blusa Lisa"]
    assert [i["code"] for i in _ok(bia.get(P, params={"q": "4"}))["items"]] == [4]  # pelo SKU
    assert _ok(bia.get(P, params={"q": "%"}))["items"] == []  # curinga é literal
    item = _ok(bia.get(P, params={"q": "Agasalho"}))["items"][0]
    assert (item["variant_count"], item["price_min"], item["price_max"]) == (1, "10.00", "10.00")
    _ok(bia.patch(f"{P}/{item['id']}", json={"status": "inativo"}))
    inativos = _ok(bia.get(P, params={"status": "inativo"}))["items"]
    assert [i["name"] for i in inativos] == ["Agasalho"]
    _erro(bia.get(P, params={"cursor": "lixo"}), 422, "cursor_invalido")


# ---------- entre empresas ----------


def test_outra_empresa_nao_ve_nem_altera(
    cenario: Cenario, grade: dict[str, dict[str, Any]]
) -> None:
    prod = _camiseta(cenario.bia, grade)
    dani = cenario.dani
    variante = prod["variants"][0]["id"]
    _erro(dani.get(f"{P}/{prod['id']}"), 404, "produto_nao_encontrado")
    _erro(
        dani.patch(f"{P}/{prod['id']}", json={"status": "inativo"}), 404, "produto_nao_encontrado"
    )
    _erro(
        dani.patch(f"{P}/{prod['id']}/variants/{variante}", json={"price": "0.01"}),
        404,
        "variante_nao_encontrada",
    )
    _erro(
        dani.patch(f"{A}/{grade['tam']['id']}", json={"name": "Xa"}),
        404,
        "atributo_nao_encontrado",
    )
    _erro(
        dani.post(P, json={"name": "Xa", "price": "1.00", "category_id": _categoria(cenario)}),
        404,
        "categoria_nao_encontrada",
    )
    assert _ok(dani.get(P))["items"] == [] and _ok(dani.get(A)) == [] and _ok(dani.get(C)) == []
    assert _ok(cenario.ana.get(f"{P}/{prod['id']}"))["variants"][0]["price"] == "59.90"


def _categoria(c: Cenario) -> str:
    return str(_ok(c.bia.post(C, json={"name": "Só de A"}), 201)["id"])


def test_rls_isola_catalogo_no_banco(
    cenario: Cenario, grade: dict[str, dict[str, Any]], app_engine: Engine
) -> None:
    _camiseta(cenario.bia, grade)
    with app_engine.begin() as conn:
        conn.execute(
            text(
                "SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"
            ),
            {"u": cenario.ids["dani"], "t": cenario.b},
        )
        for tabela in (
            "products",
            "product_variants",
            "catalog_attributes",
            "product_variant_values",
        ):
            assert conn.execute(text(f"SELECT count(*) FROM {tabela}")).scalar_one() == 0  # noqa: S608


def test_fk_composta_impede_misturar_empresas(
    cenario: Cenario, grade: dict[str, dict[str, Any]], sync_engine: Engine
) -> None:
    """Mesmo por fora do RLS (dono do banco), a variante de B não aponta para valor de A."""
    _ok(cenario.dani.post(P, json={"name": "Boné", "price": "1.00"}), 201)
    valor_a = _ids(grade["tam"], "P")[0]
    with pytest.raises((IntegrityError, DBAPIError), match="fk_product_variant_values_value"):
        with sync_engine.begin() as conn:
            variante_b = conn.execute(
                text("SELECT id FROM product_variants WHERE tenant_id = :b"), {"b": cenario.b}
            ).scalar_one()
            conn.execute(
                text("INSERT INTO product_variant_values VALUES (:v, :val, :b)"),
                {"v": variante_b, "val": valor_a, "b": cenario.b},
            )


def test_codigo_sequencial_sob_concorrencia(cenario: Cenario) -> None:
    def criar(par: tuple[TestClient, str]) -> int:
        cliente, nome = par
        return int(_ok(cliente.post(P, json={"name": nome, "price": "1.00"}), 201)["code"])

    with ThreadPoolExecutor(2) as pool:
        codigos = sorted(pool.map(criar, [(cenario.ana, "Um"), (cenario.bia, "Dois")]))
    assert codigos == [1, 2]
