"""Código interno das variantes e leitura por código (CAT-002, ADR-0026) contra Postgres real.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from sysordem_api.catalog.codes import internal_code
from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

A = "/api/v1/catalog/attributes"
P = "/api/v1/products"
L = "/api/v1/catalog/codes"
CONTEXTO = "SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"
EAN = "7891000315507"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


def _produto(c: TestClient, nome: str = "Boné", **kw: Any) -> dict[str, Any]:
    return _ok(c.post(P, json={"name": nome, "price": "10.00", "cost": "4.00"} | kw), 201)  # type: ignore[no-any-return]


def _camiseta(c: TestClient) -> dict[str, Any]:
    attr = _ok(c.post(A, json={"name": "Tamanho", "values": [{"value": v} for v in "PMG"]}), 201)
    grade = [{"attribute_id": attr["id"], "value_ids": [v["id"] for v in attr["values"]]}]
    return _produto(c, "Camiseta", grade=grade)


def _codigos(produto: dict[str, Any]) -> list[str]:
    return [v["internal_code"] for v in produto["variants"]]


def test_toda_variante_ganha_codigo_em_sequencia(cenario: Cenario) -> None:
    camiseta = _camiseta(cenario.bia)
    assert sorted(_codigos(camiseta)) == [internal_code(n) for n in (1, 2, 3)]
    # Acrescentar variante continua a sequência; outro produto também.
    bone = _produto(cenario.bia)
    assert _codigos(bone) == [internal_code(4)]
    # O código interno não muda ao cadastrar o EAN depois.
    url = f"{P}/{bone['id']}/variants/{bone['variants'][0]['id']}"
    v = _ok(cenario.bia.patch(url, json={"barcode": EAN, "sku": "BONE-1"}))
    assert (v["barcode"], v["internal_code"]) == (EAN, internal_code(4))
    # O código interno é ignorado no PATCH (não faz parte da alteração).
    _ok(cenario.bia.patch(url, json={"internal_code": internal_code(99)}))
    assert _ok(cenario.bia.get(f"{P}/{bone['id']}"))["variants"][0]["internal_code"] == (
        internal_code(4)
    )


def test_cada_empresa_tem_a_propria_sequencia(cenario: Cenario) -> None:
    a = _produto(cenario.bia, "Boné A")
    b = _produto(cenario.dani, "Boné B")
    assert _codigos(a) == _codigos(b) == [internal_code(1)]
    # O mesmo número em empresas diferentes: cada uma lê só o próprio item.
    assert _ok(cenario.bia.get(f"{L}/{internal_code(1)}"))["product_id"] == a["id"]
    assert _ok(cenario.dani.get(f"{L}/{internal_code(1)}"))["product_id"] == b["id"]


def test_leitura_por_codigo(cenario: Cenario) -> None:
    bone = _produto(cenario.bia)
    variante = bone["variants"][0]
    _ok(cenario.bia.patch(f"{P}/{bone['id']}/variants/{variante['id']}", json={"barcode": EAN}))

    por_ean = _ok(cenario.bia.get(f"{L}/{EAN}"))
    assert (por_ean["matched"], por_ean["variant"]["id"]) == ("barcode", variante["id"])
    assert (por_ean["product_name"], por_ean["product_code"], por_ean["unit"]) == ("Boné", 1, "un")
    assert por_ean["variant"]["cost"] == "4.00"

    por_interno = _ok(cenario.bia.get(f"{L}/{internal_code(1)}"))
    assert (por_interno["matched"], por_interno["variant"]["id"]) == (
        "internal_code",
        variante["id"],
    )
    # Equipe lê o código, mas não vê custo.
    assert _ok(cenario.caio.get(f"{L}/{internal_code(1)}"))["variant"]["cost"] is None
    # Item inativo também é achado: quem chama decide se pode vender.
    _ok(cenario.bia.patch(f"{P}/{bone['id']}", json={"status": "inativo"}))
    assert _ok(cenario.bia.get(f"{L}/{EAN}"))["variant"]["id"] == variante["id"]

    _erro(cenario.bia.get(f"{L}/{internal_code(2)}"), 404, "codigo_nao_encontrado")
    _erro(cenario.bia.get(f"{L}/abc12345"), 422, "dados_invalidos")
    _erro(cenario.bia.get(f"{L}/1234567"), 422, "dados_invalidos")
    # Outra empresa não acha o item de A nem pelo EAN.
    _erro(cenario.dani.get(f"{L}/{EAN}"), 404, "codigo_nao_encontrado")


def test_busca_de_produtos_acha_pelo_codigo_interno(cenario: Cenario) -> None:
    _produto(cenario.bia, "Boné")
    camiseta = _camiseta(cenario.bia)
    codigo = camiseta["variants"][0]["internal_code"]
    achados = _ok(cenario.bia.get(P, params={"q": codigo}))["items"]
    assert [p["id"] for p in achados] == [camiseta["id"]]


def test_codigo_de_barras_nao_pode_ser_codigo_interno_de_outra(cenario: Cenario) -> None:
    um = _produto(cenario.bia, "Um")
    dois = _produto(cenario.bia, "Dois")
    url = f"{P}/{dois['id']}/variants/{dois['variants'][0]['id']}"
    _erro(
        cenario.bia.patch(url, json={"barcode": um["variants"][0]["internal_code"]}),
        409,
        "codigo_barras_em_uso",
    )
    # O próprio código interno como código de barras não confunde a leitura.
    proprio = dois["variants"][0]["internal_code"]
    assert _ok(cenario.bia.patch(url, json={"barcode": proprio}))["barcode"] == proprio


def test_geracao_pula_numero_ja_usado_como_codigo_de_barras(cenario: Cenario) -> None:
    um = _produto(cenario.bia, "Um")  # código 1
    url = f"{P}/{um['id']}/variants/{um['variants'][0]['id']}"
    _ok(cenario.bia.patch(url, json={"barcode": internal_code(2)}))  # EAN de outro sistema
    dois = _produto(cenario.bia, "Dois")
    assert _codigos(dois) == [internal_code(3)]
    assert _ok(cenario.bia.get(f"{L}/{internal_code(2)}"))["matched"] == "barcode"


def test_codigos_unicos_sob_concorrencia(cenario: Cenario) -> None:
    def criar(par: tuple[TestClient, str]) -> list[str]:
        cliente, nome = par
        return _codigos(_produto(cliente, nome))

    with ThreadPoolExecutor(2) as pool:
        codigos = sorted(
            c for cs in pool.map(criar, [(cenario.ana, "Um"), (cenario.bia, "Dois")]) for c in cs
        )
    assert codigos == [internal_code(1), internal_code(2)]


def test_banco_impede_mudar_codigo_e_voltar_contador(
    cenario: Cenario, sync_engine: Engine, app_engine: Engine
) -> None:
    _produto(cenario.bia)
    # Nem o dono do banco muda o código interno nem volta o contador.
    with pytest.raises(DBAPIError, match="código interno da variante não muda"):
        with sync_engine.begin() as conn:
            conn.execute(
                text("UPDATE product_variants SET internal_code = :c WHERE tenant_id = :a"),
                {"c": internal_code(50), "a": cenario.a},
            )
    with pytest.raises(DBAPIError, match="contador de código interno não pode voltar"):
        with sync_engine.begin() as conn:
            conn.execute(
                text("UPDATE catalog_counters SET last_internal_code = 0 WHERE tenant_id = :a"),
                {"a": cenario.a},
            )
    with pytest.raises(DBAPIError, match="ck_product_variants_internal_code"):
        with sync_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO product_variants (id, tenant_id, product_id, sku, internal_code,"
                    " price, status, option_key, created_at, updated_at)"
                    " SELECT gen_random_uuid(), tenant_id, product_id, 'X', '7891000315507',"
                    " price, status, 'x', now(), now() FROM product_variants WHERE tenant_id = :a"
                ),
                {"a": cenario.a},
            )
    # A API (sysordem_app) não apaga o contador, e não vê o de outra empresa.
    with pytest.raises(DBAPIError, match="permission denied"):
        with app_engine.begin() as conn:
            conn.execute(
                text(CONTEXTO),
                {"u": cenario.ids["bia"], "t": cenario.a},
            )
            conn.execute(text("DELETE FROM catalog_counters"))
    with app_engine.begin() as conn:
        conn.execute(
            text(CONTEXTO),
            {"u": cenario.ids["dani"], "t": cenario.b},
        )
        assert conn.execute(text("SELECT count(*) FROM catalog_counters")).scalar_one() == 0


def test_migracao_desce_sobe_e_preenche_variantes_existentes(
    cenario: Cenario, sync_engine: Engine
) -> None:
    """0012 desce e sobe de novo com dados: as variantes antigas ganham código em sequência."""
    from alembic import command

    camiseta = _camiseta(cenario.bia)  # 3 variantes
    bone_b = _produto(cenario.dani, "Boné B")
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0011")
    try:
        # Antes da 0012 nada impedia um código de barras na faixa 20: a migração pula esse número.
        with sync_engine.begin() as conn:
            conn.execute(
                text("UPDATE product_variants SET barcode = :c WHERE id = :v"),
                {"c": internal_code(2), "v": camiseta["variants"][0]["id"]},
            )
        with sync_engine.connect() as conn:
            colunas = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns"
                    " WHERE table_name = 'product_variants' AND column_name = 'internal_code'"
                )
            ).all()
            assert colunas == []
    finally:
        command.upgrade(cfg, "head")

    with sync_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT tenant_id::text, internal_code FROM product_variants"
                " ORDER BY tenant_id, internal_code"
            )
        ).all()
        contadores: dict[str, int] = dict(
            conn.execute(
                text("SELECT tenant_id::text, last_internal_code FROM catalog_counters")
            ).all()
        )
    por_empresa: dict[str, list[str]] = {}
    for tenant, code in rows:
        por_empresa.setdefault(tenant, []).append(code)
    assert por_empresa[cenario.a] == [internal_code(n) for n in (1, 3, 4)]
    assert por_empresa[cenario.b] == [internal_code(1)]
    assert contadores == {cenario.a: 4, cenario.b: 1}
    # Depois da migração, a sequência continua de onde parou.
    assert _codigos(_produto(cenario.bia, "Novo")) == [internal_code(5)]
    assert bone_b["variants"][0]["internal_code"] == internal_code(1)
