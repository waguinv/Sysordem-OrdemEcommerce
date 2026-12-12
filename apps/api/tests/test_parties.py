"""Clientes e fornecedores (CUS-001, ADR-0021) contra Postgres real.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa). Documentos de teste são números válidos gerados, não de
pessoas reais.
"""

import json
import uuid
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from sqlalchemy import Engine, text

pytestmark = pytest.mark.integration

C = "/api/v1/customers"
F = "/api/v1/suppliers"
L = "/api/v1/price-lists"
P = "/api/v1/products"
Q = "/api/v1/pricing/quote"

CPF = "529.982.247-25"
CPF2 = "111.444.777-35"
CNPJ = "11.222.333/0001-81"
CNPJ_ALFA = "12.ABC.345/01DE-35"
ENDERECO = {
    "zip_code": "01310-100",
    "street": "Av. Paulista",
    "number": "1000",
    "district": "Bela Vista",
    "city": "São Paulo",
    "state": "SP",
}


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code
    return body


def _auditoria(engine: Engine, tenant: str, acao: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT entity_id, changes, reason FROM audit_log"
                " WHERE tenant_id = :t AND action = :a ORDER BY occurred_at"
            ),
            {"t": tenant, "a": acao},
        )
        return [dict(r._mapping) for r in rows]


def _cliente(c: httpx.Client | Any, **campos: Any) -> dict[str, Any]:
    return _ok(c.post(C, json={"name": "Ana Souza"} | campos), 201)  # type: ignore[no-any-return]


# ---------- cadastro ----------


def test_cadastro_minimo_e_completo(cenario: Cenario) -> None:
    bia = cenario.bia
    rapido = _cliente(
        bia, name="Cliente do balcão", phone="(11) 98765-4321", phone_is_whatsapp=True
    )
    assert (rapido["phone"], rapido["phone_is_whatsapp"], rapido["document"]) == (
        "11987654321",
        True,
        None,
    )
    assert rapido["status"] == "ativo" and rapido["addresses"] == []

    completo = _cliente(
        bia,
        document=CPF,
        email="ana@exemplo.com",
        accepts_marketing=True,
        addresses=[ENDERECO | {"label": "Casa"}, ENDERECO | {"number": "S/N", "label": "Loja"}],
    )
    assert completo["document"] == "52998224725" and completo["document_masked"] is False
    assert completo["marketing_consent_at"] is not None
    assert [(a["label"], a["is_default"]) for a in completo["addresses"]] == [
        ("Casa", True),
        ("Loja", False),
    ]
    pj = _cliente(bia, kind="pj", name="Ana Modas ME", trade_name="Ana Modas", document=CNPJ_ALFA)
    assert pj["document"] == "12ABC34501DE35"


def test_documento_unico_por_empresa(cenario: Cenario) -> None:
    bia = cenario.bia
    primeiro = _cliente(bia, document=CPF)
    body = _erro(
        bia.post(C, json={"name": "Outra Ana", "document": "52998224725"}),
        409,
        "documento_ja_cadastrado",
    )
    assert body["details"] == {"id": primeiro["id"]}
    outro = _cliente(bia, name="Bruno", document=CPF2)
    _erro(bia.patch(f"{C}/{outro['id']}", json={"document": CPF}), 409, "documento_ja_cadastrado")
    # Outra empresa pode ter o mesmo cliente.
    _cliente(cenario.dani, document=CPF)


def test_equipe_ve_cpf_mascarado_e_nao_troca_documento(cenario: Cenario) -> None:
    bia, caio = cenario.bia, cenario.caio
    ana = _cliente(bia, document=CPF, phone="11987654321", addresses=[ENDERECO])
    pj = _cliente(bia, kind="pj", name="Loja X", document=CNPJ)

    visto = _ok(caio.get(f"{C}/{ana['id']}"))
    assert (visto["document"], visto["document_masked"]) == ("***.982.247-**", True)
    assert visto["phone"] == "11987654321" and len(visto["addresses"]) == 1
    assert _ok(caio.get(f"{C}/{pj['id']}"))["document"] == "11222333000181"  # CNPJ é público
    # Busca pelo CPF completo acha o cadastro, mascarado.
    page = _ok(caio.get(C, params={"q": CPF}))
    assert [(i["id"], i["document"]) for i in page["items"]] == [(ana["id"], "***.982.247-**")]

    _erro(caio.patch(f"{C}/{ana['id']}", json={"document": CPF2}), 403, "sem_permissao")
    _erro(caio.patch(f"{C}/{ana['id']}", json={"document": None}), 403, "sem_permissao")
    # Enviar o mesmo documento não é troca; e a equipe edita o resto.
    _ok(caio.patch(f"{C}/{ana['id']}", json={"document": CPF, "notes": "Prefere PIX"}))
    # Quem ainda não tem documento pode receber um da equipe.
    sem = _cliente(caio, name="Carla")
    assert _ok(caio.patch(f"{C}/{sem['id']}", json={"document": CPF2}))["document_masked"] is True
    assert _ok(bia.get(f"{C}/{sem['id']}"))["document"] == "11144477735"


def test_alteracao_parcial_enderecos_e_consentimento(cenario: Cenario, sync_engine: Engine) -> None:
    bia = cenario.bia
    ana = _cliente(bia, addresses=[ENDERECO], email="ana@exemplo.com")
    assert ana["marketing_consent_at"] is None
    novo = _ok(
        bia.patch(
            f"{C}/{ana['id']}",
            json={
                "email": None,
                "accepts_marketing": True,
                "addresses": [
                    ENDERECO | {"label": "Casa"},
                    ENDERECO | {"is_default": True, "label": "Trabalho"},
                ],
            },
        )
    )
    assert novo["email"] is None and novo["name"] == "Ana Souza"
    assert novo["accepts_marketing"] is True and novo["marketing_consent_at"] is not None
    assert [(a["label"], a["is_default"]) for a in novo["addresses"]] == [
        ("Trabalho", True),
        ("Casa", False),
    ]
    _erro(bia.patch(f"{C}/{ana['id']}", json={"trade_name": "X Modas"}), 422, "dados_invalidos")
    _erro(bia.patch(f"{C}/{ana['id']}", json={"document": CNPJ}), 422, "dados_invalidos")
    _erro(bia.patch(f"{C}/{ana['id']}", json={"name": None}), 422, "dados_invalidos")

    regs = _auditoria(sync_engine, cenario.a, "cliente.alterado")
    assert [r["changes"] for r in regs] == [{"campos": ["accepts_marketing", "addresses", "email"]}]
    # Nenhum valor pessoal na trilha.
    tudo = json.dumps([r["changes"] for r in _auditoria(sync_engine, cenario.a, "cliente.criado")])
    assert "ana@exemplo.com" not in tudo and "Paulista" not in tudo


def test_lista_paginada_busca_e_inativos(cenario: Cenario) -> None:
    bia = cenario.bia
    for nome in ("Carlos", "ana", "Beatriz", "Daniel"):
        _cliente(bia, name=nome, phone=f"119{len(nome)}7654321"[:11])
    beatriz = _ok(bia.get(C, params={"q": "beat"}))["items"][0]
    _ok(bia.patch(f"{C}/{beatriz['id']}", json={"status": "inativo"}))

    nomes: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = _ok(bia.get(C, params=params))
        nomes += [i["name"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert nomes == ["ana", "Carlos", "Daniel"]
    assert [i["name"] for i in _ok(bia.get(C, params={"status": "inativo"}))["items"]] == [
        "Beatriz"
    ]
    assert [i["name"] for i in _ok(bia.get(C, params={"q": "7654"}))["items"]]
    _erro(bia.get(C, params={"cursor": "lixo"}), 422, "cursor_invalido")


# ---------- anonimização ----------


def test_so_o_dono_anonimiza_e_nao_tem_volta(cenario: Cenario, sync_engine: Engine) -> None:
    ana, bia = cenario.ana, cenario.bia
    cli = _cliente(
        bia,
        document=CPF,
        email="ana@exemplo.com",
        phone="11987654321",
        notes="Mora perto",
        accepts_marketing=True,
        addresses=[ENDERECO],
    )
    _erro(bia.post(f"{C}/{cli['id']}/anonymize", json={"reason": "Pedido"}), 403, "sem_permissao")
    _erro(
        cenario.caio.post(f"{C}/{cli['id']}/anonymize", json={"reason": "Pedido"}),
        403,
        "sem_permissao",
    )

    anon = _ok(
        ana.post(f"{C}/{cli['id']}/anonymize", json={"reason": "Pedido do titular por e-mail"})
    )
    assert anon["id"] == cli["id"] and anon["name"] == "Cliente anonimizado"
    for campo in ("document", "email", "phone", "notes", "trade_name", "price_list_id"):
        assert anon[campo] is None, campo
    assert anon["addresses"] == [] and anon["accepts_marketing"] is False
    assert anon["status"] == "inativo" and anon["anonymized_at"] is not None

    _erro(
        ana.post(f"{C}/{cli['id']}/anonymize", json={"reason": "De novo"}),
        409,
        "cliente_anonimizado",
    )
    _erro(bia.patch(f"{C}/{cli['id']}", json={"name": "Volta"}), 409, "cliente_anonimizado")
    # Some das listas, mas o id continua (pedidos antigos).
    assert _ok(bia.get(C, params={"status": "inativo"}))["items"] == []
    assert _ok(bia.get(f"{C}/{cli['id']}"))["name"] == "Cliente anonimizado"
    # O documento fica livre para um novo cadastro.
    _cliente(bia, document=CPF)

    (reg,) = _auditoria(sync_engine, cenario.a, "cliente.anonimizado")
    assert reg["reason"] == "Pedido do titular por e-mail" and reg["changes"] is None
    with sync_engine.connect() as conn:
        n = conn.execute(
            text("SELECT count(*) FROM customer_addresses WHERE customer_id = :c"), {"c": cli["id"]}
        ).scalar_one()
    assert n == 0


# ---------- lista de preço do cliente ----------


def test_cliente_leva_a_lista_de_preco_para_o_calculo(cenario: Cenario) -> None:
    bia = cenario.bia
    produto = _ok(bia.post(P, json={"name": "Boné", "price": "40.00"}), 201)
    v = produto["variants"][0]["id"]
    rev = _ok(bia.post(L, json={"name": "Revendedor"}), 201)
    _ok(bia.put(f"{L}/{rev['id']}/items", json={"items": [{"variant_id": v, "price": "30.00"}]}))

    cli = _cliente(bia, price_list_id=rev["id"])
    itens = [{"variant_id": v, "quantity": "1"}]
    q = _ok(bia.post(Q, json={"items": itens, "customer_id": cli["id"]}))
    assert (q["items"][0]["rule"], q["items"][0]["unit_price"]) == ("lista", "30.00")

    # Lista desligada: o cliente volta ao varejo, sem erro.
    _ok(bia.patch(f"{L}/{rev['id']}", json={"status": "inativa"}))
    q = _ok(bia.post(Q, json={"items": itens, "customer_id": cli["id"]}))
    assert q["items"][0]["rule"] == "varejo"
    # E não pode ser vinculada enquanto desligada.
    _erro(bia.post(C, json={"name": "Zé", "price_list_id": rev["id"]}), 404, "lista_nao_encontrada")

    _erro(
        bia.post(Q, json={"items": itens, "customer_id": str(uuid.uuid4())}),
        404,
        "cliente_nao_encontrado",
    )
    _ok(cenario.ana.post(f"{C}/{cli['id']}/anonymize", json={"reason": "Pedido do titular"}))
    _erro(
        bia.post(Q, json={"items": itens, "customer_id": cli["id"]}), 404, "cliente_nao_encontrado"
    )


# ---------- fornecedores ----------


def test_fornecedores_so_para_gestao(cenario: Cenario, sync_engine: Engine) -> None:
    bia, caio = cenario.bia, cenario.caio
    f = _ok(
        bia.post(
            F,
            json={
                "name": "Malharia Sul Ltda",
                "trade_name": "Malharia Sul",
                "document": CNPJ,
                "contact_name": "Rui",
                "phone": "(47) 3333-4444",
            },
        ),
        201,
    )
    assert (f["kind"], f["document"], f["phone"]) == ("pj", "11222333000181", "4733334444")
    _erro(bia.post(F, json={"name": "Outra", "document": CNPJ}), 409, "documento_ja_cadastrado")
    alterado = _ok(bia.patch(f"{F}/{f['id']}", json={"status": "inativo", "contact_name": None}))
    assert alterado["status"] == "inativo" and alterado["contact_name"] is None
    assert _ok(bia.get(F))["items"] == []
    assert [i["name"] for i in _ok(bia.get(F, params={"status": "inativo"}))["items"]] == [
        "Malharia Sul Ltda"
    ]
    _erro(
        bia.patch(f"{F}/{f['id']}", json={"document": "11.222.333/0001-82"}), 422, "dados_invalidos"
    )

    for r in (caio.get(F), caio.get(f"{F}/{f['id']}"), caio.post(F, json={"name": "Xa"})):
        _erro(r, 403, "sem_permissao")
    (reg,) = _auditoria(sync_engine, cenario.a, "fornecedor.alterado")
    assert reg["changes"] == {"campos": ["contact_name", "status"]}


# ---------- isolamento ----------


def test_outra_empresa_nao_ve_nem_mexe(cenario: Cenario) -> None:
    bia, dani = cenario.bia, cenario.dani
    cli = _cliente(bia, document=CPF)
    forn = _ok(bia.post(F, json={"name": "Malharia Sul"}), 201)
    _erro(dani.get(f"{C}/{cli['id']}"), 404, "cliente_nao_encontrado")
    _erro(dani.patch(f"{C}/{cli['id']}", json={"name": "Hack"}), 404, "cliente_nao_encontrado")
    _erro(
        dani.post(f"{C}/{cli['id']}/anonymize", json={"reason": "xxx"}),
        404,
        "cliente_nao_encontrado",
    )
    _erro(dani.get(f"{F}/{forn['id']}"), 404, "fornecedor_nao_encontrado")
    _erro(dani.patch(f"{F}/{forn['id']}", json={"name": "Hack"}), 404, "fornecedor_nao_encontrado")
    assert _ok(dani.get(C, params={"q": CPF}))["items"] == []
    assert _ok(dani.get(F))["items"] == []
    # Lista de preço de A não serve para cliente de B.
    rev_a = _ok(bia.post(L, json={"name": "Revendedor"}), 201)
    _erro(
        dani.post(C, json={"name": "Zé", "price_list_id": rev_a["id"]}), 404, "lista_nao_encontrada"
    )
    assert _ok(bia.get(f"{C}/{cli['id']}"))["name"] == "Ana Souza"


def test_rls_isola_cadastros_no_banco(cenario: Cenario, app_engine: Engine) -> None:
    _cliente(cenario.bia, addresses=[ENDERECO])
    _ok(cenario.bia.post(F, json={"name": "Malharia Sul"}), 201)
    with app_engine.begin() as conn:
        conn.execute(
            text(
                "SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"
            ),
            {"u": cenario.ids["dani"], "t": cenario.b},
        )
        for tabela in ("customers", "customer_addresses", "suppliers"):
            assert conn.execute(text(f"SELECT count(*) FROM {tabela}")).scalar_one() == 0  # noqa: S608


def test_banco_recusa_documento_fora_do_formato_e_anonimizado_com_dado(
    cenario: Cenario, sync_engine: Engine
) -> None:
    cli = _cliente(cenario.bia, document=CPF)
    with sync_engine.connect() as conn:
        for sql in (
            "UPDATE customers SET document = '123' WHERE id = :c",
            "UPDATE customers SET anonymized_at = now(), status = 'inativo' WHERE id = :c",
        ):
            with pytest.raises(Exception, match="violates check"), conn.begin():
                conn.execute(text(sql), {"c": cli["id"]})
