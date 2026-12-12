"""Preços: varejo, atacado por mínimo de peças e listas (PRI-001, ADR-0020) contra Postgres.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import uuid
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

pytestmark = pytest.mark.integration

A = "/api/v1/catalog/attributes"
P = "/api/v1/products"
L = "/api/v1/price-lists"
Q = "/api/v1/pricing/quote"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code
    return body


@pytest.fixture
def camiseta(cenario: Cenario) -> dict[str, str]:
    """Camiseta P/M/G a 50,00 (un) e Tecido a 30,00 o kg; devolve SKU → variant_id."""
    bia = cenario.bia
    vals = [{"value": v} for v in ("P", "M", "G")]
    tam = _ok(bia.post(A, json={"name": "Tamanho", "values": vals}), 201)
    grade = [{"attribute_id": tam["id"], "value_ids": [v["id"] for v in tam["values"]]}]
    cam = _ok(bia.post(P, json={"name": "Camiseta", "price": "50.00", "grade": grade}), 201)
    tecido = _ok(bia.post(P, json={"name": "Tecido", "price": "30.00", "unit": "kg"}), 201)
    ids = {v["sku"]: v["id"] for v in cam["variants"]}
    ids["TECIDO"] = tecido["variants"][0]["id"]
    ids["_produto"] = cam["id"]
    return ids


def _atacado(c: TestClient) -> dict[str, Any]:
    listas = _ok(c.get(L))
    assert listas[0]["kind"] == "atacado"
    return listas[0]  # type: ignore[no-any-return]


def _precos(c: TestClient, lista: str, **precos: str | None) -> dict[str, int]:
    """Grava preços por variant_id (as chaves já são ids)."""
    items = [{"variant_id": v, "price": p} for v, p in precos.items()]
    return _ok(c.put(f"{L}/{lista}/items", json={"items": items}))  # type: ignore[no-any-return]


def _calc(c: TestClient, *itens: tuple[str, str], lista: str | None = None) -> Any:
    body: dict[str, Any] = {"items": [{"variant_id": v, "quantity": q} for v, q in itens]}
    if lista:
        body["price_list_id"] = lista
    return _ok(c.post(Q, json=body))


def _por_sku(quote: dict[str, Any]) -> dict[str, tuple[str, str, str]]:
    return {i["sku"]: (i["rule"], i["unit_price"], i["total"]) for i in quote["items"]}


def _ligar_atacado(c: TestClient, ids: dict[str, str], minimo: int = 6) -> str:
    lista = _atacado(c)["id"]
    _precos(c, lista, **{ids["1-P"]: "40.00", ids["1-M"]: "40.00", ids["TECIDO"]: "25.00"})
    _ok(c.patch(f"{L}/{lista}", json={"status": "ativa", "min_quantity": minimo}))
    return lista  # type: ignore[no-any-return]


def _auditoria(engine: Engine, tenant: str, acao: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT entity_id, changes FROM audit_log"
                " WHERE tenant_id = :t AND action = :a ORDER BY occurred_at"
            ),
            {"t": tenant, "a": acao},
        )
        return [dict(r._mapping) for r in rows]


# ---------- atacado ----------


def test_atacado_nasce_desligado(cenario: Cenario, camiseta: dict[str, str]) -> None:
    listas = _ok(cenario.bia.get(L))
    assert [
        (x["name"], x["kind"], x["status"], x["min_quantity"], x["item_count"]) for x in listas
    ] == [("Atacado", "atacado", "inativa", 6, 0)]
    # Segunda consulta não cria outra.
    assert len(_ok(cenario.ana.get(L))) == 1
    q = _calc(cenario.bia, (camiseta["1-P"], "10"))
    assert _por_sku(q) == {"1-P": ("varejo", "50.00", "500.00")}
    assert q["wholesale"] == {
        "active": False,
        "min_quantity": None,
        "counted": "10",
        "reached": False,
        "missing": "0",
    }
    assert q["savings"] == "0.00"


def test_atacado_vale_para_tudo_ao_atingir_o_minimo(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    bia, ids = cenario.bia, camiseta
    lista = _ligar_atacado(bia, ids)

    # 5 peças: ainda varejo, faltando 1.
    q = _calc(bia, (ids["1-P"], "2"), (ids["1-M"], "3"))
    assert {r for r, _, _ in _por_sku(q).values()} == {"varejo"}
    assert q["wholesale"]["counted"] == "5" and q["wholesale"]["missing"] == "1"
    assert q["wholesale"]["reached"] is False and q["wholesale"]["min_quantity"] == 6

    # 6 peças, de produtos e tamanhos diferentes: atacado onde há preço; G fica no varejo.
    q = _calc(bia, (ids["1-P"], "2"), (ids["1-M"], "3"), (ids["1-G"], "1"))
    assert _por_sku(q) == {
        "1-P": ("atacado", "40.00", "80.00"),
        "1-M": ("atacado", "40.00", "120.00"),
        "1-G": ("varejo", "50.00", "50.00"),
    }
    assert q["items"][0]["price_list_id"] == lista and q["items"][2]["price_list_id"] is None
    assert (q["subtotal"], q["base_subtotal"], q["savings"]) == ("250.00", "300.00", "50.00")
    assert q["wholesale"]["reached"] is True and q["wholesale"]["missing"] == "0"


def test_item_a_granel_nao_conta_mas_recebe_atacado(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    bia, ids = cenario.bia, camiseta
    _ligar_atacado(bia, ids)
    q = _calc(bia, (ids["1-P"], "5"), (ids["TECIDO"], "7.5"))
    assert q["wholesale"]["counted"] == "5" and q["wholesale"]["reached"] is False
    assert _por_sku(q)["TECIDO"] == ("varejo", "30.00", "225.00")
    # Atingido o mínimo, o tecido também vai para o atacado; centavo arredonda meio para cima.
    q = _calc(bia, (ids["1-P"], "6"), (ids["TECIDO"], "0.333"))
    assert _por_sku(q)["TECIDO"] == ("atacado", "25.00", "8.33")  # 8,325
    assert q["base_subtotal"] == "309.99"  # 300,00 + 9,99


def test_atacado_desligado_volta_ao_varejo(cenario: Cenario, camiseta: dict[str, str]) -> None:
    bia, ids = cenario.bia, camiseta
    lista = _ligar_atacado(bia, ids)
    assert _por_sku(_calc(bia, (ids["1-P"], "6")))["1-P"][0] == "atacado"
    _ok(bia.patch(f"{L}/{lista}", json={"status": "inativa"}))
    assert _por_sku(_calc(bia, (ids["1-P"], "6")))["1-P"][0] == "varejo"


# ---------- listas personalizadas ----------


def test_lista_personalizada_vence_o_atacado(cenario: Cenario, camiseta: dict[str, str]) -> None:
    bia, ids = cenario.bia, camiseta
    atacado = _ligar_atacado(bia, ids)
    rev = _ok(bia.post(L, json={"name": "  Revendedor  "}), 201)
    assert (rev["name"], rev["kind"], rev["status"], rev["min_quantity"]) == (
        "Revendedor",
        "personalizada",
        "ativa",
        None,
    )
    _precos(bia, rev["id"], **{ids["1-P"]: "45.00"})

    # Com o mínimo: P pela lista (mesmo mais cara que o atacado), M pelo atacado, G varejo.
    itens = ((ids["1-P"], "2"), (ids["1-M"], "3"), (ids["1-G"], "1"))
    q = _calc(bia, *itens, lista=rev["id"])
    assert _por_sku(q) == {
        "1-P": ("lista", "45.00", "90.00"),
        "1-M": ("atacado", "40.00", "120.00"),
        "1-G": ("varejo", "50.00", "50.00"),
    }
    assert q["items"][0]["price_list_id"] == rev["id"]
    # Sem o mínimo: a lista continua valendo.
    q = _calc(bia, (ids["1-P"], "1"), lista=rev["id"])
    assert _por_sku(q)["1-P"] == ("lista", "45.00", "45.00")

    # Lista inativa ou a de atacado não se escolhem.
    _ok(bia.patch(f"{L}/{rev['id']}", json={"status": "inativa"}))
    for lista in (rev["id"], atacado, str(uuid.uuid4())):
        body = {"items": [{"variant_id": ids["1-P"], "quantity": "1"}], "price_list_id": lista}
        _erro(bia.post(Q, json=body), 404, "lista_nao_encontrada")

    listas = _ok(bia.get(L))
    assert [(x["name"], x["item_count"]) for x in listas] == [("Atacado", 3), ("Revendedor", 1)]


def test_nome_unico_e_minimo_so_no_atacado(
    cenario: Cenario, camiseta: dict[str, str], sync_engine: Engine
) -> None:
    bia = cenario.bia
    rev = _ok(bia.post(L, json={"name": "Revendedor"}), 201)
    _erro(bia.post(L, json={"name": "revendedor"}), 409, "lista_ja_existe")
    _erro(bia.post(L, json={"name": "ATACADO"}), 409, "lista_ja_existe")
    outra = _ok(bia.post(L, json={"name": "Funcionário"}), 201)
    _erro(bia.patch(f"{L}/{outra['id']}", json={"name": "Revendedor"}), 409, "lista_ja_existe")
    _erro(bia.patch(f"{L}/{rev['id']}", json={"min_quantity": 3}), 422, "campo_so_no_atacado")
    _erro(bia.get(f"{L}/{uuid.uuid4()}"), 404, "lista_nao_encontrada")

    atacado = _atacado(bia)
    alterada = _ok(bia.patch(f"{L}/{atacado['id']}", json={"status": "ativa", "min_quantity": 12}))
    assert (alterada["status"], alterada["min_quantity"]) == ("ativa", 12)
    assert _ok(bia.get(f"{L}/{atacado['id']}"))["min_quantity"] == 12

    (criada, _) = _auditoria(sync_engine, cenario.a, "lista_preco.criada")
    assert criada["changes"] == {"name": "Revendedor"}
    (reg,) = _auditoria(sync_engine, cenario.a, "lista_preco.alterada")
    assert reg["changes"] == {
        "status": {"antes": "inativa", "depois": "ativa"},
        "min_quantity": {"antes": "6", "depois": "12"},
    }


def test_precos_em_lote_tudo_ou_nada_e_auditados(
    cenario: Cenario, camiseta: dict[str, str], sync_engine: Engine
) -> None:
    bia, ids = cenario.bia, camiseta
    lista = _atacado(bia)["id"]
    assert _precos(bia, lista, **{ids["1-P"]: "40.00", ids["1-M"]: "40.00"}) == {
        "updated": 2,
        "removed": 0,
    }
    # P igual não conta; M sai; G entra.
    assert _precos(bia, lista, **{ids["1-P"]: "40.00", ids["1-M"]: None, ids["1-G"]: "41"}) == {
        "updated": 1,
        "removed": 1,
    }
    # Sem mudança: nada a auditar.
    assert _precos(bia, lista, **{ids["1-P"]: "40.00"}) == {"updated": 0, "removed": 0}

    # Uma variante inexistente: nada é gravado.
    fantasma = str(uuid.uuid4())
    body = _erro(
        bia.put(
            f"{L}/{lista}/items",
            json={
                "items": [
                    {"variant_id": ids["1-P"], "price": "1.00"},
                    {"variant_id": fantasma, "price": "1.00"},
                ]
            },
        ),
        404,
        "variante_nao_encontrada",
    )
    assert body["details"] == [{"variant_id": fantasma}]

    page = _ok(bia.get(f"{L}/{lista}/items", params={"only_priced": True}))
    assert [(i["sku"], i["price"], i["base_price"]) for i in page["items"]] == [
        ("1-P", "40.00", "50.00"),
        ("1-G", "41.00", "50.00"),
    ]
    regs = _auditoria(sync_engine, cenario.a, "lista_preco.precos_alterados")
    assert [r["changes"]["itens"] for r in regs] == [
        [
            {"sku": "1-M", "antes": None, "depois": "40.00"},
            {"sku": "1-P", "antes": None, "depois": "40.00"},
        ],
        [
            {"sku": "1-G", "antes": None, "depois": "41.00"},
            {"sku": "1-M", "antes": "40.00", "depois": None},
        ],
    ]


def test_itens_da_lista_paginados_com_custo_so_para_quem_ve(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    bia, caio, ids = cenario.bia, cenario.caio, camiseta
    _ok(bia.patch(f"{P}/{ids['_produto']}/variants/{ids['1-P']}", json={"cost": "20.00"}))
    lista = _atacado(bia)["id"]
    _precos(bia, lista, **{ids["1-M"]: "40.00"})

    skus: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = _ok(bia.get(f"{L}/{lista}/items", params=params))
        skus += [i["sku"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert skus == ["1-P", "1-M", "1-G", "2"]

    linha = _ok(bia.get(f"{L}/{lista}/items", params={"q": "1-P"}))["items"][0]
    assert linha["cost"] == "20.00" and [o["value"] for o in linha["options"]] == ["P"]
    linha = _ok(caio.get(f"{L}/{lista}/items", params={"q": "1-P"}))["items"][0]
    assert linha["cost"] is None
    _erro(bia.get(f"{L}/{lista}/items", params={"cursor": "lixo"}), 422, "cursor_invalido")


# ---------- regras do cálculo ----------


def test_calculo_recusa_item_fora_de_venda_inexistente_ou_fracionado(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    bia, ids = cenario.bia, camiseta
    _ok(bia.patch(f"{P}/{ids['_produto']}/variants/{ids['1-G']}", json={"status": "inativo"}))
    body = {"items": [{"variant_id": ids["1-G"], "quantity": "1"}]}
    assert _erro(bia.post(Q, json=body), 409, "variante_inativa")["details"] == [
        {"variant_id": ids["1-G"], "sku": "1-G"}
    ]
    body = {"items": [{"variant_id": str(uuid.uuid4()), "quantity": "1"}]}
    _erro(bia.post(Q, json=body), 404, "variante_nao_encontrada")
    body = {"items": [{"variant_id": ids["1-P"], "quantity": "1.5"}]}
    _erro(bia.post(Q, json=body), 422, "quantidade_fracionada")
    # Variante inativa some da tela de preços.
    lista = _atacado(bia)["id"]
    page = _ok(bia.get(f"{L}/{lista}/items"))
    assert [i["sku"] for i in page["items"]] == ["1-P", "1-M", "2"]


def test_equipe_ve_e_calcula_mas_nao_altera(cenario: Cenario, camiseta: dict[str, str]) -> None:
    caio, ids = cenario.caio, camiseta
    lista = _atacado(caio)["id"]
    _ok(caio.get(f"{L}/{lista}"))
    _ok(caio.get(f"{L}/{lista}/items"))
    _calc(caio, (ids["1-P"], "1"))
    _erro(caio.post(L, json={"name": "Minha"}), 403, "sem_permissao")
    _erro(caio.patch(f"{L}/{lista}", json={"status": "ativa"}), 403, "sem_permissao")
    item = {"items": [{"variant_id": ids["1-P"], "price": "1.00"}]}
    _erro(caio.put(f"{L}/{lista}/items", json=item), 403, "sem_permissao")
    assert _atacado(caio)["status"] == "inativa"


# ---------- isolamento ----------


def test_outra_empresa_nao_ve_nem_usa(cenario: Cenario, camiseta: dict[str, str]) -> None:
    bia, dani, ids = cenario.bia, cenario.dani, camiseta
    lista_a = _ligar_atacado(bia, ids)
    rev_a = _ok(bia.post(L, json={"name": "Revendedor"}), 201)["id"]

    for lista in (lista_a, rev_a):
        _erro(dani.get(f"{L}/{lista}"), 404, "lista_nao_encontrada")
        _erro(dani.get(f"{L}/{lista}/items"), 404, "lista_nao_encontrada")
        _erro(dani.patch(f"{L}/{lista}", json={"status": "inativa"}), 404, "lista_nao_encontrada")
        item = {"items": [{"variant_id": ids["1-P"], "price": "1.00"}]}
        _erro(dani.put(f"{L}/{lista}/items", json=item), 404, "lista_nao_encontrada")
    _erro(
        dani.post(Q, json={"items": [{"variant_id": ids["1-P"], "quantity": "1"}]}),
        404,
        "variante_nao_encontrada",
    )
    # Lista de B com variante de A: a variante não existe para B.
    lista_b = _atacado(dani)["id"]
    item = {"items": [{"variant_id": ids["1-P"], "price": "1.00"}]}
    _erro(dani.put(f"{L}/{lista_b}/items", json=item), 404, "variante_nao_encontrada")
    assert [x["name"] for x in _ok(dani.get(L))] == ["Atacado"]
    assert _ok(dani.get(f"{L}/{lista_b}/items"))["items"] == []
    # A continua como estava.
    assert _ok(bia.get(f"{L}/{lista_a}"))["status"] == "ativa"


def test_rls_isola_precos_no_banco(
    cenario: Cenario, camiseta: dict[str, str], app_engine: Engine
) -> None:
    _ligar_atacado(cenario.bia, camiseta)
    with app_engine.begin() as conn:
        conn.execute(
            text(
                "SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"
            ),
            {"u": cenario.ids["dani"], "t": cenario.b},
        )
        for tabela in ("price_lists", "price_list_items"):
            assert conn.execute(text(f"SELECT count(*) FROM {tabela}")).scalar_one() == 0  # noqa: S608


def test_banco_recusa_preco_zero_e_segundo_atacado(
    cenario: Cenario, camiseta: dict[str, str], sync_engine: Engine
) -> None:
    lista = _atacado(cenario.bia)["id"]
    with sync_engine.connect() as conn:
        for sql in (
            "INSERT INTO price_list_items (price_list_id, variant_id, tenant_id, price, updated_at)"
            " VALUES (:l, :v, :t, 0, now())",
            "INSERT INTO price_lists (id, tenant_id, name, kind, status, min_quantity,"
            " created_at, updated_at) VALUES (gen_random_uuid(), :t, 'Outro', 'atacado',"
            " 'ativa', 6, now(), now())",
            "INSERT INTO price_lists (id, tenant_id, name, kind, status, min_quantity,"
            " created_at, updated_at) VALUES (gen_random_uuid(), :t, 'Sem', 'personalizada',"
            " 'ativa', 6, now(), now())",
        ):
            with pytest.raises(Exception, match="violates"), conn.begin():
                conn.execute(text(sql), {"l": lista, "v": camiseta["1-P"], "t": cenario.a})
    assert _atacado(cenario.bia)["item_count"] == 0
