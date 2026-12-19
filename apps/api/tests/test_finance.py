"""Financeiro: contas a pagar e a receber, baixa, estorno e cancelamento (FIN-001, ADR-0046)
contra Postgres.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.migrate import alembic_config
from sysordem_api.plans.service import today

pytestmark = pytest.mark.integration

FIN = "/api/v1/finance"
CAT = f"{FIN}/categories"
CONTAS = f"{FIN}/entries"
PARC = f"{FIN}/installments"
CLI = "/api/v1/customers"
FORN = "/api/v1/suppliers"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code
    return body


def _chave() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def _dia(delta: int) -> str:
    return (today() + timedelta(days=delta)).isoformat()


def _conta(
    c: TestClient, kind: str = "pagar", parcelas: list[tuple[int, str]] | None = None, **kw: Any
) -> httpx.Response:
    itens = parcelas or [(5, "100.00")]
    body = {
        "kind": kind,
        "description": "Aluguel da loja",
        "installments": [{"due_date": _dia(d), "amount": v} for d, v in itens],
    } | kw
    return c.post(CONTAS, json=body, headers=_chave())


def _baixa(c: TestClient, parcela: str, valor: str, **kw: Any) -> httpx.Response:
    body = {"amount": valor, "paid_on": _dia(0), "method": "pix"} | kw
    return c.post(f"{PARC}/{parcela}/payments", json=body, headers=_chave())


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


# ---------- fluxo ----------


def test_conta_a_pagar_parcelada_baixa_parcial_estorno(
    cenario: Cenario, sync_engine: Engine
) -> None:
    bia = cenario.bia
    forn = _ok(bia.post(FORN, json={"name": "Malharia Sul"}), 201)
    cat = _ok(bia.post(CAT, json={"kind": "pagar", "name": "Fornecedores"}), 201)
    chave = _chave()
    body = {
        "kind": "pagar",
        "description": "  Malharia   nota 123 ",
        "supplier_id": forn["id"],
        "category_id": cat["id"],
        "document": "123",
        "installments": [
            {"due_date": _dia(-3), "amount": "300.00"},
            {"due_date": _dia(27), "amount": "300.00"},
            {"due_date": _dia(57), "amount": "300.01"},
        ],
    }
    conta = _ok(bia.post(CONTAS, json=body, headers=chave), 201)
    assert conta["description"] == "Malharia nota 123"
    assert (conta["total"], conta["paid_amount"]) == ("900.01", "0.00")
    assert (conta["party_name"], conta["category_name"]) == ("Malharia Sul", "Fornecedores")
    p1, p2, _ = conta["installments"]
    assert [p["number"] for p in conta["installments"]] == [1, 2, 3]
    assert (p1["overdue"], p2["overdue"], p1["count"]) == (True, False, 3)
    # Reenvio com a mesma chave: a mesma conta, nada duplicado.
    again = bia.post(CONTAS, json=body, headers=chave)
    assert again.status_code == 200 and again.json()["id"] == conta["id"]
    _erro(
        bia.post(CONTAS, json=body | {"document": "999"}, headers=chave),
        409,
        "chave_idempotencia_reutilizada",
    )

    # Baixa parcial e depois o resto.
    e = _erro(_baixa(bia, p1["id"], "300.01"), 409, "valor_maior_que_o_saldo")
    assert e["details"] == {"remaining": "300.00"}
    _erro(_baixa(bia, p1["id"], "10.00", paid_on=_dia(1)), 422, "data_futura")
    parc = _ok(_baixa(bia, p1["id"], "100.00", method="dinheiro"), 201)
    assert (parc["status"], parc["paid_amount"], parc["remaining"]) == (
        "aberta",
        "100.00",
        "200.00",
    )
    assert parc["overdue"] is True
    chave_baixa = _chave()
    resto = {"amount": "200.00", "paid_on": _dia(0), "method": "boleto"}
    parc = _ok(bia.post(f"{PARC}/{p1['id']}/payments", json=resto, headers=chave_baixa), 201)
    assert (parc["status"], parc["remaining"], parc["overdue"]) == ("paga", "0.00", False)
    # Reenvio da mesma baixa não paga de novo.
    r = bia.post(f"{PARC}/{p1['id']}/payments", json=resto, headers=chave_baixa)
    assert r.status_code == 200 and len(r.json()["payments"]) == 2
    _erro(_baixa(bia, p1["id"], "1.00"), 409, "parcela_nao_aberta")

    # Estorno: lançamento novo, parcela volta a aberta, só uma vez.
    baixa = parc["payments"][1]
    _erro(
        bia.post(f"{FIN}/payments/{baixa['id']}/reverse", json={"reason": "x"}),
        422,
        "dados_invalidos",
    )
    parc = _ok(bia.post(f"{FIN}/payments/{baixa['id']}/reverse", json={"reason": "Boleto voltou"}))
    assert (parc["status"], parc["paid_amount"]) == ("aberta", "100.00")
    kinds = [(p["kind"], p["reversed"]) for p in parc["payments"]]
    assert kinds == [("baixa", False), ("baixa", True), ("estorno", False)]
    _erro(
        bia.post(f"{FIN}/payments/{baixa['id']}/reverse", json={"reason": "De novo"}),
        409,
        "baixa_ja_estornada",
    )
    estorno = parc["payments"][2]
    _erro(
        bia.post(f"{FIN}/payments/{estorno['id']}/reverse", json={"reason": "Estorno"}),
        404,
        "baixa_nao_encontrada",
    )

    # Cancelar com pagamento em vigor não pode.
    _erro(
        bia.post(f"{CONTAS}/{conta['id']}/cancel", json={"reason": "Errado"}),
        409,
        "conta_com_baixa",
    )
    # Trilha de auditoria.
    assert len(_auditoria(sync_engine, cenario.a, "financeiro.conta_criada")) == 1
    assert len(_auditoria(sync_engine, cenario.a, "financeiro.baixa")) == 2
    est = _auditoria(sync_engine, cenario.a, "financeiro.estorno")
    assert [x["reason"] for x in est] == ["Boleto voltou"]


def test_cancelar_alterar_e_vencimento(cenario: Cenario, sync_engine: Engine) -> None:
    ana = cenario.ana
    cli = _ok(ana.post(CLI, json={"name": "Joana Prado"}), 201)
    conta = _ok(_conta(ana, "receber", [(10, "50.00"), (40, "50.00")], customer_id=cli["id"]), 201)
    assert conta["party_name"] == "Joana Prado"
    p1 = conta["installments"][0]
    novo = _ok(ana.patch(f"{PARC}/{p1['id']}", json={"due_date": _dia(15)}))
    assert novo["due_date"] == _dia(15)
    alt = _ok(
        ana.patch(f"{CONTAS}/{conta['id']}", json={"description": "Venda fiada", "notes": "x"})
    )
    assert (alt["description"], alt["notes"], alt["party_name"]) == (
        "Venda fiada",
        "x",
        "Joana Prado",
    )
    alt = _ok(ana.patch(f"{CONTAS}/{conta['id']}", json={"customer_id": None}))
    assert alt["party_name"] is None
    _erro(ana.patch(f"{CONTAS}/{conta['id']}", json={"description": None}), 422, "dados_invalidos")
    # Pagou e estornou: pode cancelar.
    parc = _ok(_baixa(ana, p1["id"], "50.00"), 201)
    _ok(ana.post(f"{FIN}/payments/{parc['payments'][0]['id']}/reverse", json={"reason": "Errei"}))
    can = _ok(ana.post(f"{CONTAS}/{conta['id']}/cancel", json={"reason": "Lançada em dobro"}))
    assert can["cancel_reason"] == "Lançada em dobro"
    assert {p["status"] for p in can["installments"]} == {"cancelada"}
    assert {p["remaining"] for p in can["installments"]} == {"0.00"}
    # Reenvio do cancelamento devolve o mesmo; depois nada muda.
    _ok(ana.post(f"{CONTAS}/{conta['id']}/cancel", json={"reason": "De novo"}))
    _erro(ana.patch(f"{CONTAS}/{conta['id']}", json={"notes": "y"}), 409, "conta_cancelada")
    _erro(_baixa(ana, p1["id"], "1.00"), 409, "parcela_nao_aberta")
    _erro(ana.patch(f"{PARC}/{p1['id']}", json={"due_date": _dia(1)}), 409, "parcela_nao_aberta")
    assert len(_auditoria(sync_engine, cenario.a, "financeiro.conta_cancelada")) == 1
    assert len(_auditoria(sync_engine, cenario.a, "financeiro.vencimento_alterado")) == 1


def test_validacoes_da_conta(cenario: Cenario) -> None:
    bia = cenario.bia
    cli = _ok(bia.post(CLI, json={"name": "Rita"}), 201)
    forn = _ok(bia.post(FORN, json={"name": "Fornecedora"}), 201)
    cat_receber = _ok(bia.post(CAT, json={"kind": "receber", "name": "Vendas"}), 201)
    _erro(bia.post(CAT, json={"kind": "receber", "name": "VENDAS"}), 409, "categoria_ja_existe")
    _ok(bia.post(CAT, json={"kind": "pagar", "name": "Vendas"}), 201)  # outro tipo, pode
    _erro(_conta(bia, "pagar", customer_id=cli["id"]), 422, "dados_invalidos")
    _erro(_conta(bia, "receber", supplier_id=forn["id"]), 422, "dados_invalidos")
    _erro(_conta(bia, "pagar", category_id=cat_receber["id"]), 404, "categoria_nao_encontrada")
    _erro(_conta(bia, "pagar", supplier_id=str(uuid.uuid4())), 404, "fornecedor_nao_encontrado")
    _erro(
        _conta(bia, "pagar", [(10, "1.00"), (5, "1.00")]), 422, "dados_invalidos"
    )  # fora de ordem
    _erro(_conta(bia, "pagar", [(1, "0.00")]), 422, "dados_invalidos")
    _erro(_conta(bia, "pagar", [(i, "1.00") for i in range(37)]), 422, "dados_invalidos")
    r = bia.post(
        CONTAS,
        json={
            "kind": "pagar",
            "description": "x",
            "installments": [{"due_date": _dia(1), "amount": 10}],
        },
        headers=_chave(),
    )
    _erro(r, 422, "dados_invalidos")  # dinheiro como número
    _erro(
        bia.post(CONTAS, json={"kind": "pagar", "description": "x", "installments": []}),
        422,
        "dados_invalidos",
    )  # sem chave e sem parcela
    conta = _ok(_conta(bia, "pagar", supplier_id=forn["id"]), 201)
    _erro(
        bia.patch(f"{CONTAS}/{conta['id']}", json={"customer_id": cli["id"]}),
        422,
        "pessoa_nao_combina",
    )


def test_lista_filtros_busca_e_resumo(cenario: Cenario) -> None:
    ana = cenario.ana
    forn = _ok(ana.post(FORN, json={"name": "Tecidos Norte", "trade_name": "Norte"}), 201)
    venc = _ok(_conta(ana, "pagar", [(-2, "40.00")], description="Luz"), 201)
    _ok(_conta(ana, "pagar", [(0, "10.00")], description="Internet"), 201)
    _ok(
        _conta(
            ana,
            "pagar",
            [(5, "20.00"), (20, "30.00")],
            description="Tecido",
            supplier_id=forn["id"],
        ),
        201,
    )
    rec = _ok(_conta(ana, "receber", [(3, "70.00")], description="Venda fiada"), 201)
    _ok(_baixa(ana, rec["installments"][0]["id"], "25.00"), 201)

    todas = _ok(ana.get(PARC))["items"]
    assert [i["description"] for i in todas] == [
        "Luz",
        "Internet",
        "Venda fiada",
        "Tecido",
        "Tecido",
    ]
    assert [
        i["description"] for i in _ok(ana.get(PARC, params={"status": "vencidas"}))["items"]
    ] == ["Luz"]
    pagar = _ok(ana.get(PARC, params={"kind": "receber"}))["items"]
    assert [(i["remaining"], i["paid_amount"]) for i in pagar] == [("45.00", "25.00")]
    assert [i["party_name"] for i in _ok(ana.get(PARC, params={"q": "norte"}))["items"]] == [
        "Norte",
        "Norte",
    ]
    periodo = _ok(ana.get(PARC, params={"from": _dia(1), "to": _dia(10)}))["items"]
    assert [i["description"] for i in periodo] == ["Venda fiada", "Tecido"]
    # Paginação estável por vencimento.
    p1 = _ok(ana.get(PARC, params={"limit": 2}))
    p2 = _ok(ana.get(PARC, params={"limit": 2, "cursor": p1["next_cursor"]}))
    p3 = _ok(ana.get(PARC, params={"limit": 2, "cursor": p2["next_cursor"]}))
    assert [i["id"] for i in p1["items"] + p2["items"] + p3["items"]] == [i["id"] for i in todas]
    assert p3["next_cursor"] is None
    _erro(ana.get(PARC, params={"cursor": "lixo"}), 422, "cursor_invalido")

    # Pagar a de luz e ver o resumo.
    _ok(_baixa(ana, venc["installments"][0]["id"], "40.00", method="transferencia"), 201)
    res = _ok(ana.get(f"{FIN}/summary"))
    assert res["pagar"] == {
        "overdue": "0.00",
        "overdue_count": 0,
        "due_today": "10.00",
        "next_7_days": "20.00",
        "next_30_days": "50.00",
        "settled_this_month": "40.00",
    }
    assert (res["receber"]["next_7_days"], res["receber"]["settled_this_month"]) == (
        "45.00",
        "25.00",
    )
    pagas = _ok(ana.get(PARC, params={"status": "pagas"}))["items"]
    assert [i["description"] for i in pagas] == ["Luz"]
    detalhe = _ok(ana.get(f"{CONTAS}/{venc['id']}"))
    assert detalhe["installments"][0]["payments"][0]["created_by_name"]


# ---------- permissões, plano e isolamento ----------


def test_equipe_nao_ve_o_financeiro(cenario: Cenario, sync_engine: Engine) -> None:
    caio, bia = cenario.caio, cenario.bia
    conta = _ok(_conta(bia), 201)
    for r in (
        caio.get(PARC),
        caio.get(f"{FIN}/summary"),
        caio.get(f"{CONTAS}/{conta['id']}"),
        _conta(caio),
        _baixa(caio, conta["installments"][0]["id"], "1.00"),
    ):
        _erro(r, 403, "sem_permissao")
    _erro(bia.post(CONTAS, json={}, headers={"X-Requested-With": ""}), 403, "csrf")
    # Cobrança bloqueada: lê, mas não lança.
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE tenants SET blocked_by_central = true WHERE id = :t"), {"t": cenario.a}
        )
    _erro(_conta(bia), 402, "assinatura_bloqueada")
    _erro(_baixa(bia, conta["installments"][0]["id"], "1.00"), 402, "assinatura_bloqueada")
    _ok(bia.get(PARC))


def test_empresa_b_nao_alcanca_a(cenario: Cenario, app_engine: Engine) -> None:
    bia, dani = cenario.bia, cenario.dani
    cli_a = _ok(bia.post(CLI, json={"name": "Cliente de A"}), 201)
    cat_a = _ok(bia.post(CAT, json={"kind": "receber", "name": "Vendas"}), 201)
    conta = _ok(_conta(bia, "receber", customer_id=cli_a["id"], category_id=cat_a["id"]), 201)
    parc = _ok(_baixa(bia, conta["installments"][0]["id"], "10.00"), 201)
    pid = conta["installments"][0]["id"]
    assert _ok(dani.get(PARC))["items"] == []
    assert _ok(dani.get(CAT)) == []
    assert _ok(dani.get(f"{FIN}/summary"))["receber"]["next_7_days"] == "0.00"
    _erro(dani.get(f"{CONTAS}/{conta['id']}"), 404, "conta_nao_encontrada")
    _erro(dani.get(f"{PARC}/{pid}"), 404, "parcela_nao_encontrada")
    _erro(_baixa(dani, pid, "1.00"), 404, "parcela_nao_encontrada")
    _erro(dani.patch(f"{PARC}/{pid}", json={"due_date": _dia(9)}), 404, "parcela_nao_encontrada")
    _erro(dani.patch(f"{CONTAS}/{conta['id']}", json={"notes": "x"}), 404, "conta_nao_encontrada")
    _erro(
        dani.post(f"{CONTAS}/{conta['id']}/cancel", json={"reason": "Invasão"}),
        404,
        "conta_nao_encontrada",
    )
    _erro(
        dani.post(
            f"{FIN}/payments/{parc['payments'][0]['id']}/reverse", json={"reason": "Invasão"}
        ),
        404,
        "baixa_nao_encontrada",
    )
    # B não usa cliente nem categoria de A.
    _erro(_conta(dani, "receber", customer_id=cli_a["id"]), 404, "cliente_nao_encontrado")
    _erro(_conta(dani, "receber", category_id=cat_a["id"]), 404, "categoria_nao_encontrada")
    with app_engine.begin() as conn:  # papel da API, contexto da empresa B: nada da A
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": cenario.b})
        for tabela in (
            "finance_entries",
            "finance_installments",
            "finance_payments",
            "finance_categories",
        ):
            assert conn.scalar(text(f"SELECT count(*) FROM {tabela}")) == 0  # noqa: S608


def test_duas_baixas_ao_mesmo_tempo_nao_passam_do_valor(cenario: Cenario) -> None:
    bia = cenario.bia
    conta = _ok(_conta(bia, "pagar", [(1, "100.00")]), 201)
    pid = conta["installments"][0]["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        rs = list(pool.map(lambda _: _baixa(bia, pid, "60.00"), range(2)))
    assert sorted(r.status_code for r in rs) == [201, 409]
    assert _ok(bia.get(f"{PARC}/{pid}"))["paid_amount"] == "60.00"


def test_banco_recusa_parcela_incoerente(cenario: Cenario, sync_engine: Engine) -> None:
    conta = _ok(_conta(cenario.bia, "pagar", [(1, "100.00")]), 201)
    pid = conta["installments"][0]["id"]
    for sql in (
        "UPDATE finance_installments SET paid_amount = 150 WHERE id = :i",
        "UPDATE finance_installments SET status = 'paga' WHERE id = :i",
        "UPDATE finance_installments SET paid_amount = 10, status = 'cancelada' WHERE id = :i",
    ):
        with pytest.raises(Exception, match="ck_finance_installments"), sync_engine.begin() as c:
            c.execute(text(sql), {"i": pid})


def test_migracao_0028_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _ok(_conta(cenario.bia), 201)
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0027")
    try:
        with sync_engine.connect() as conn:
            for t in (
                "finance_entries",
                "finance_installments",
                "finance_payments",
                "finance_categories",
            ):
                assert conn.scalar(text(f"SELECT to_regclass('{t}')")) is None
            assert conn.scalar(text("SELECT count(*) FROM tenants")) == 2  # ninguém some
    finally:
        command.upgrade(cfg, "head")
    with sync_engine.connect() as conn:
        assert conn.scalar(text("SELECT to_regclass('finance_payments')")) is not None
