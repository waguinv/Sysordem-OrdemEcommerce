"""Expedição, parte A (FUL-001, ADR-0030) contra Postgres e Redis.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import uuid
from decimal import Decimal
from decimal import Decimal as D
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

PED = "/api/v1/orders"
TAR = "/api/v1/fulfillment/tasks"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


@pytest.fixture
def produtos(cenario: Cenario) -> list[dict[str, Any]]:
    """Camiseta (50,00) e Boné (30,00), 10 de cada em estoque. Devolve as variantes."""
    bia = cenario.bia
    out = []
    for nome, preco in (("Camiseta", "50.00"), ("Boné", "30.00")):
        p = _ok(bia.post("/api/v1/products", json={"name": nome, "price": preco}), 201)
        out.append(p["variants"][0])
    entrada = {
        "type": "entrada",
        "items": [{"variant_id": v["id"], "quantity": "10"} for v in out],
    }
    r = bia.post(
        "/api/v1/stock/movements", json=entrada, headers={"Idempotency-Key": "carga-expedicao"}
    )
    _ok(r, 201)
    return out


def _pedido(c: TestClient, itens: list[tuple[str, str]], confirmar: bool = True) -> dict[str, Any]:
    body = {"items": [{"variant_id": v, "quantity": q} for v, q in itens], "close": True}
    p = _ok(c.post(PED, json=body, headers={"Idempotency-Key": str(uuid.uuid4())}), 201)
    if confirmar:
        _ok(c.post(f"{PED}/{p['id']}/confirm", json={"payment_method": "dinheiro"}))
    return p  # type: ignore[no-any-return]


def _tarefa(c: TestClient, pedido: dict[str, Any]) -> dict[str, Any]:
    return _ok(c.get(f"{PED}/{pedido['id']}/fulfillment"))  # type: ignore[no-any-return]


def _ler(
    c: TestClient, tarefa: dict[str, Any], code: str, qtd: str = "1", status: int = 200
) -> dict[str, Any]:
    r = c.post(f"{TAR}/{tarefa['id']}/scans", json={"code": code, "quantity": qtd})
    return _ok(r, status)  # type: ignore[no-any-return]


def _saldo(c: TestClient, variant_id: str) -> Decimal:
    itens = _ok(c.get("/api/v1/stock/balances"))["items"]
    return Decimal(next(i["on_hand"] for i in itens if i["variant_id"] == variant_id))


def test_pedido_confirmado_gera_uma_tarefa_e_entra_na_fila(
    cenario: Cenario, produtos: list[dict[str, Any]], sync_engine: Engine
) -> None:
    caio, dani = cenario.caio, cenario.dani
    camiseta, bone = produtos
    rascunho = _pedido(caio, [(camiseta["id"], "1")], confirmar=False)
    _erro(caio.get(f"{PED}/{rascunho['id']}/fulfillment"), 404, "tarefa_nao_encontrada")

    p1 = _pedido(caio, [(camiseta["id"], "2"), (bone["id"], "1")])
    p2 = _pedido(caio, [(bone["id"], "1")])
    # Confirmar de novo não duplica.
    _ok(caio.post(f"{PED}/{p1['id']}/confirm", json={"payment_method": "dinheiro"}))
    with sync_engine.connect() as conn:
        total = conn.execute(
            text("SELECT count(*) FROM fulfillment_tasks WHERE order_id = :o"), {"o": p1["id"]}
        ).scalar_one()
        # p1 vira entrega (o teste não cadastra endereço): retirada vem primeiro na fila.
        conn.execute(
            text("UPDATE orders SET delivery_method = 'entrega' WHERE id = :o"), {"o": p1["id"]}
        )
        conn.commit()
    assert total == 1

    t1 = _tarefa(caio, p1)
    assert (t1["status"], t1["order_number"], t1["items_count"]) == (
        "a_separar",
        p1["number"],
        3,
    )
    assert [(i["sku"], D(i["quantity"]), D(i["picked"])) for i in t1["items"]] == [
        (camiseta["sku"], D(2), D(0)),
        (bone["sku"], D(1), D(0)),
    ]
    fila = _ok(caio.get(TAR, params={"stage": "separar"}))
    assert [f["order_id"] for f in fila] == [p2["id"], p1["id"]]
    assert _ok(caio.get(TAR, params={"stage": "conferir"})) == []
    # Outra empresa não vê.
    assert _ok(dani.get(TAR)) == []
    _erro(dani.get(f"{TAR}/{t1['id']}"), 404, "tarefa_nao_encontrada")
    _erro(dani.post(f"{TAR}/{t1['id']}/start-picking", json={}), 404, "tarefa_nao_encontrada")


def test_separar_conferir_e_fechar_volumes(
    cenario: Cenario, produtos: list[dict[str, Any]], sync_engine: Engine
) -> None:
    ana, bia, caio = cenario.ana, cenario.bia, cenario.caio
    camiseta, bone = produtos
    p = _pedido(caio, [(camiseta["id"], "2"), (bone["id"], "1")])
    t = _tarefa(caio, p)
    _erro(caio.post(f"{TAR}/{t['id']}/scans", json={"code": "X"}), 409, "transicao_invalida")

    t = _ok(caio.post(f"{TAR}/{t['id']}/start-picking", json={}))
    assert (t["status"], t["picker_id"]) == ("separando", cenario.ids["caio"])
    assert _ok(caio.get(f"{PED}/{p['id']}"))["status"] == "em_separacao"
    _erro(bia.post(f"{TAR}/{t['id']}/start-picking", json={}), 409, "tarefa_com_outra_pessoa")
    _ler(bia, t, camiseta["internal_code"], status=409)  # não é quem está separando
    _erro(caio.post(f"{PED}/{p['id']}/status", json={"to": "embalado"}), 409, "use_a_expedicao")

    # Código que não é da tarefa: recusado e gravado.
    _erro(caio.post(f"{TAR}/{t['id']}/scans", json={"code": "7890000000000"}), 409, "item_errado")
    t = _ler(caio, t, camiseta["internal_code"])
    t = _ler(caio, t, camiseta["sku"].lower())  # SKU sem diferenciar maiúsculas
    _erro(
        caio.post(f"{TAR}/{t['id']}/scans", json={"code": camiseta["internal_code"]}),
        409,
        "quantidade_excedida",
    )
    _erro(
        caio.post(f"{TAR}/{t['id']}/items/{t['items'][1]['id']}/confirm", json={"quantity": "1"}),
        409,
        "leitura_obrigatoria",
    )
    _erro(caio.post(f"{TAR}/{t['id']}/finish-picking"), 409, "separacao_incompleta")
    t = _ler(caio, t, bone["internal_code"])
    assert [D(i["picked"]) for i in t["items"]] == [2, 1]
    assert t["wrong_scans"] == 2
    t = _ok(caio.post(f"{TAR}/{t['id']}/finish-picking"))
    assert t["status"] == "a_conferir" and t["picked_at"] is not None

    # Conferência: bia começa, ana assume.
    t = _ok(bia.post(f"{TAR}/{t['id']}/start-checking", json={}))
    _erro(ana.post(f"{TAR}/{t['id']}/start-checking", json={}), 409, "tarefa_com_outra_pessoa")
    t = _ok(ana.post(f"{TAR}/{t['id']}/start-checking", json={"take_over": True}))
    assert t["packer_id"] == cenario.ids["ana"]
    t = _ler(ana, t, camiseta["internal_code"], "2")
    _erro(ana.post(f"{TAR}/{t['id']}/pack", json={"packages": [{}]}), 409, "conferencia_incompleta")
    t = _ler(ana, t, bone["internal_code"])
    t = _ok(
        ana.post(
            f"{TAR}/{t['id']}/pack",
            json={"packages": [{"weight_grams": 800}, {"weight_grams": 300, "height_cm": 10}]},
        )
    )
    assert t["status"] == "embalado" and t["packed_at"] is not None
    assert [(v["number"], v["total"], v["weight_grams"]) for v in t["packages"]] == [
        (1, 2, 800),
        (2, 2, 300),
    ]
    assert _ok(caio.get(f"{PED}/{p['id']}"))["status"] == "embalado"
    assert _ok(caio.get(TAR)) == []  # saiu da fila
    with sync_engine.connect() as conn:
        acoes = (
            conn.execute(
                text("SELECT action FROM audit_log WHERE action LIKE 'expedicao.%' ORDER BY 1")
            )
            .scalars()
            .all()
        )
        erradas = conn.execute(
            text("SELECT count(*) FROM fulfillment_scans WHERE ok = false AND user_id = :u"),
            {"u": cenario.ids["caio"]},
        ).scalar_one()
    assert acoes == ["expedicao.embalada", "expedicao.tarefa_assumida"]
    assert erradas == 2  # código errado e quantidade a mais (a tentativa da bia nem conta)


def test_devolver_a_separacao_e_confirmar_sem_ler(
    cenario: Cenario, produtos: list[dict[str, Any]]
) -> None:
    ana, caio = cenario.ana, cenario.caio
    camiseta = produtos[0]
    _erro(
        caio.patch("/api/v1/fulfillment-settings", json={"scan_required": False}),
        403,
        "sem_permissao",
    )
    assert _ok(ana.patch("/api/v1/fulfillment-settings", json={"scan_required": False})) == {
        "scan_required": False
    }
    p = _pedido(caio, [(camiseta["id"], "2")])
    t = _ok(caio.post(f"{TAR}/{_tarefa(caio, p)['id']}/start-picking", json={}))
    item = t["items"][0]["id"]
    t = _ok(caio.post(f"{TAR}/{t['id']}/items/{item}/confirm", json={"quantity": "2"}))
    t = _ok(caio.post(f"{TAR}/{t['id']}/finish-picking"))
    t = _ok(caio.post(f"{TAR}/{t['id']}/start-checking", json={}))
    _erro(caio.post(f"{TAR}/{t['id']}/return-to-picking", json={}), 422, "dados_invalidos")
    t = _ok(caio.post(f"{TAR}/{t['id']}/return-to-picking", json={"reason": "Peça trocada"}))
    assert (t["status"], t["picker_id"], D(t["items"][0]["picked"])) == ("a_separar", None, D(0))


def test_falta_espera_decisao_do_gestor(
    cenario: Cenario, produtos: list[dict[str, Any]], sync_engine: Engine
) -> None:
    bia, caio = cenario.bia, cenario.caio
    camiseta = produtos[0]
    p = _pedido(caio, [(camiseta["id"], "3")])
    assert _saldo(caio, camiseta["id"]) == Decimal("7")
    t = _ok(caio.post(f"{TAR}/{_tarefa(caio, p)['id']}/start-picking", json={}))
    item = t["items"][0]["id"]
    t = _ler(caio, t, camiseta["internal_code"])
    falta = {"item_id": item, "quantity": "3", "reason": "nao_encontrado"}
    _erro(caio.post(f"{TAR}/{t['id']}/shortages", json=falta), 409, "quantidade_excedida")
    falta["quantity"] = "2"
    t = _ok(caio.post(f"{TAR}/{t['id']}/shortages", json=falta), 201)
    assert D(t["items"][0]["short"]) == 2
    t = _ok(caio.post(f"{TAR}/{t['id']}/finish-picking"))
    assert t["status"] == "com_falta"
    assert _saldo(caio, camiseta["id"]) == Decimal("7")  # sem decisão, estoque não muda
    assert [f["order_id"] for f in _ok(caio.get(TAR, params={"stage": "decidir"}))] == [p["id"]]

    decisao = {"decision": "aguardar_reposicao", "reason": "Chega amanhã"}
    _erro(caio.post(f"{TAR}/{t['id']}/decision", json=decisao), 403, "sem_permissao")
    t = _ok(bia.post(f"{TAR}/{t['id']}/decision", json=decisao))
    assert (t["status"], D(t["items"][0]["picked"]), D(t["items"][0]["short"])) == (
        "a_separar",
        D(1),
        D(0),
    )
    assert t["shortages"][0]["status"] == "aguardando_reposicao"

    # Volta a separar, falta de novo, e o gestor cancela o pedido.
    t = _ok(caio.post(f"{TAR}/{t['id']}/start-picking", json={}))
    t = _ok(caio.post(f"{TAR}/{t['id']}/shortages", json=falta), 201)
    t = _ok(caio.post(f"{TAR}/{t['id']}/finish-picking"))
    cancelar = {"decision": "cancelar_pedido", "reason": "Sem peça para repor"}
    t = _ok(bia.post(f"{TAR}/{t['id']}/decision", json=cancelar))
    assert t["status"] == "cancelado"
    assert _ok(caio.get(f"{PED}/{p['id']}"))["status"] == "cancelado"
    assert [s["status"] for s in t["shortages"]] == ["aguardando_reposicao", "baixada"]
    # Estorno da venda devolve 3; a saída da falta tira 2: ficam as 8 que existem de fato.
    assert _saldo(caio, camiseta["id"]) == Decimal("8")
    with sync_engine.connect() as conn:
        saida = conn.execute(
            text(
                "SELECT m.reason, i.quantity FROM stock_movements m "
                "JOIN stock_movement_items i ON i.movement_id = m.id "
                "WHERE m.source_type = 'divergencia'"
            )
        ).one()
    assert saida[0].startswith(f"Falta na separação do pedido {p['number']}")
    assert saida[1] == Decimal("-2")
    _erro(bia.post(f"{TAR}/{t['id']}/decision", json=cancelar), 409, "transicao_invalida")


def test_cancelar_ou_entregar_direto_fecha_a_tarefa(
    cenario: Cenario, produtos: list[dict[str, Any]]
) -> None:
    bia, caio = cenario.bia, cenario.caio
    camiseta = produtos[0]
    p = _pedido(caio, [(camiseta["id"], "1")])
    t = _ok(caio.post(f"{TAR}/{_tarefa(caio, p)['id']}/start-picking", json={}))
    _ok(bia.post(f"{PED}/{p['id']}/cancel", json={"reason": "Cliente desistiu"}))
    assert _tarefa(caio, p)["status"] == "cancelado"
    _ler(caio, t, camiseta["internal_code"], status=409)
    assert _saldo(caio, camiseta["id"]) == Decimal("10")  # separação cancelada devolve

    balcao = _pedido(caio, [(camiseta["id"], "1")])
    _ok(caio.post(f"{PED}/{balcao['id']}/status", json={"to": "entregue"}))
    assert _tarefa(caio, balcao)["status"] == "cancelado"


def test_migracao_0016_desce_e_sobe(
    cenario: Cenario, produtos: list[dict[str, Any]], sync_engine: Engine
) -> None:
    from alembic import command

    _pedido(cenario.caio, [(produtos[0]["id"], "1")])
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0015")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('fulfillment_tasks')")) is None
    finally:
        command.upgrade(cfg, "head")
    # Subiu de novo: confirmar volta a criar tarefa.
    p = _pedido(cenario.caio, [(produtos[0]["id"], "1")])
    assert _tarefa(cenario.caio, p)["status"] == "a_separar"
