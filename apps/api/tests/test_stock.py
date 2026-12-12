"""Estoque com ledger e reserva (INV-001, ADR-0019) contra Postgres real.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa). Reservas não têm rota: são testadas pelo serviço, com o
mesmo contexto de RLS que a API usa.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor
from sysordem_api.config import Settings
from sysordem_api.db import make_engine, make_sessionmaker, set_rls_context
from sysordem_api.stock import service

pytestmark = pytest.mark.integration

A = "/api/v1/catalog/attributes"
P = "/api/v1/products"
S = "/api/v1/stock"
M = f"{S}/movements"


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code
    return body


def _mov(c: TestClient, body: dict[str, Any], key: str | None = None) -> httpx.Response:
    return c.post(M, json=body, headers={"Idempotency-Key": key or str(uuid.uuid4())})


def _entrada(c: TestClient, *itens: tuple[str, str], **kw: Any) -> dict[str, Any]:
    items = [{"variant_id": v, "quantity": q} for v, q in itens]
    return _ok(_mov(c, {"type": "entrada", "items": items} | kw), 201)  # type: ignore[no-any-return]


def _saldos(c: TestClient, **params: Any) -> dict[str, dict[str, Decimal]]:
    page = _ok(c.get(f"{S}/balances", params=params | {"limit": 100}))
    return {
        i["sku"]: {k: Decimal(i[k]) for k in ("on_hand", "reserved", "available")}
        for i in page["items"]
    }


@pytest.fixture
def camiseta(cenario: Cenario) -> dict[str, str]:
    """Camiseta P/M/G (un) e Tecido em kg; devolve SKU → variant_id."""
    bia = cenario.bia
    vals = [{"value": v} for v in ("P", "M", "G")]
    tam = _ok(bia.post(A, json={"name": "Tamanho", "values": vals}), 201)
    grade = [{"attribute_id": tam["id"], "value_ids": [v["id"] for v in tam["values"]]}]
    cam = _ok(bia.post(P, json={"name": "Camiseta", "price": "50.00", "grade": grade}), 201)
    tecido = _ok(bia.post(P, json={"name": "Tecido", "price": "30.00", "unit": "kg"}), 201)
    ids = {v["sku"]: v["id"] for v in cam["variants"]}
    ids["TECIDO"] = tecido["variants"][0]["id"]
    return ids


def _servico[T](
    settings: Settings, user: str, tenant: str, fn: Callable[[AsyncSession], Awaitable[T]]
) -> T:
    """Roda uma função do serviço numa transação com o RLS da empresa (como a API)."""

    async def run() -> T:
        engine = make_engine(settings.database_url.get_secret_value())
        try:
            async with make_sessionmaker(engine)() as db:
                await set_rls_context(db, uuid.UUID(user), uuid.UUID(tenant))
                result = await fn(db)
                await db.commit()
                return result
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _ator(user: str) -> Actor:
    return Actor(user_id=uuid.UUID(user), origin="api")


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


# ---------- entrada, saldo e histórico ----------


def test_entrada_atualiza_saldo_e_guarda_historico(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    bia, p, m = cenario.bia, camiseta["1-P"], camiseta["1-M"]
    deps = _ok(bia.get(f"{S}/warehouses"))
    assert [(d["name"], d["is_default"]) for d in deps] == [("Principal", True)]
    mov = _ok(
        _mov(
            bia,
            {
                "type": "entrada",
                "reason": "Nota 123",
                "items": [
                    {"variant_id": p, "quantity": "5", "unit_cost": "20.00"},
                    {"variant_id": m, "quantity": "3"},
                ],
            },
        ),
        201,
    )
    assert mov["type"] == "entrada" and mov["warehouse"]["id"] == deps[0]["id"]
    assert mov["created_by"] == cenario.ids["bia"] and mov["reversed_by_id"] is None
    itens = {i["sku"]: i for i in mov["items"]}
    assert Decimal(itens["1-P"]["quantity"]) == 5 and itens["1-P"]["unit_cost"] == "20.00"
    assert Decimal(itens["1-M"]["on_hand_after"]) == 3

    saldos = _saldos(bia)
    assert list(saldos) == ["1-P", "1-M", "1-G", "2"]  # ordem da grade; sem movimento = zero
    assert saldos["1-P"] == {"on_hand": 5, "reserved": 0, "available": 5}
    assert saldos["1-G"]["on_hand"] == 0

    visto = _ok(cenario.caio.get(f"{M}/{mov['id']}"))
    assert {i["unit_cost"] for i in visto["items"]} == {None}, "equipe não vê custo"


def test_reenvio_com_a_mesma_chave_nao_lanca_duas_vezes(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    body = {"type": "entrada", "items": [{"variant_id": camiseta["1-P"], "quantity": "5"}]}
    primeiro = _ok(_mov(cenario.bia, body, "chave-0001"), 201)
    segundo = _ok(_mov(cenario.bia, body, "chave-0001"), 200)
    assert primeiro["id"] == segundo["id"]
    assert _saldos(cenario.bia)["1-P"]["on_hand"] == 5
    outro = body | {"items": [{"variant_id": camiseta["1-P"], "quantity": "6"}]}
    _erro(_mov(cenario.bia, outro, "chave-0001"), 409, "chave_idempotencia_reutilizada")
    _erro(cenario.bia.post(M, json=body), 422, "dados_invalidos")  # chave obrigatória
    # A mesma chave em outra empresa é outra chave.
    bone_b = {"type": "entrada", "items": [{"variant_id": _bone(cenario.dani), "quantity": "1"}]}
    _ok(_mov(cenario.dani, bone_b, "chave-0001"), 201)


def _bone(c: TestClient) -> str:
    return str(_ok(c.post(P, json={"name": "Boné", "price": "10.00"}), 201)["variants"][0]["id"])


def test_equipe_lanca_entrada_mas_nao_tira_nem_ajusta(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    caio, p = cenario.caio, camiseta["1-P"]
    mov = _entrada(caio, (p, "4"))
    assert _saldos(caio)["1-P"]["on_hand"] == 4
    com_custo = {
        "type": "entrada",
        "items": [{"variant_id": p, "quantity": "1", "unit_cost": "1.00"}],
    }
    for r in (
        _mov(caio, com_custo),
        _mov(
            caio,
            {"type": "saida", "reason": "avaria", "items": [{"variant_id": p, "quantity": "1"}]},
        ),
        _mov(
            caio,
            {"type": "ajuste", "reason": "contagem", "items": [{"variant_id": p, "counted": "9"}]},
        ),
        caio.post(f"{M}/{mov['id']}/reverse", json={"reason": "errei"}),
    ):
        _erro(r, 403, "sem_permissao")
    assert _saldos(caio)["1-P"]["on_hand"] == 4


# ---------- saída, ajuste e estorno ----------


def test_saida_nao_passa_do_disponivel(cenario: Cenario, camiseta: dict[str, str]) -> None:
    bia, p, m = cenario.bia, camiseta["1-P"], camiseta["1-M"]
    _entrada(bia, (p, "5"), (m, "1"))
    items = [{"variant_id": p, "quantity": "2"}, {"variant_id": m, "quantity": "2"}]
    body = {"type": "saida", "reason": "avaria", "items": items}
    erro = _erro(_mov(bia, body), 409, "saldo_insuficiente")
    assert erro["details"] == [{"variant_id": m, "available": "1.000", "requested": "2"}]
    assert _saldos(bia)["1-P"]["on_hand"] == 5, "nada muda se um item falta"
    items[1]["quantity"] = "1"
    mov = _ok(_mov(bia, body), 201)
    assert {i["sku"]: Decimal(i["quantity"]) for i in mov["items"]} == {"1-P": -2, "1-M": -1}
    assert _saldos(bia)["1-M"] == {"on_hand": 0, "reserved": 0, "available": 0}


def test_ajuste_por_contagem_lanca_a_diferenca(
    cenario: Cenario, camiseta: dict[str, str], sync_engine: Engine
) -> None:
    bia, p, m = cenario.bia, camiseta["1-P"], camiseta["1-M"]
    _entrada(bia, (p, "5"), (m, "2"))
    body = {
        "type": "ajuste",
        "reason": "inventário de dezembro",
        "items": [{"variant_id": p, "counted": "2"}, {"variant_id": m, "counted": "2"}],
    }
    mov = _ok(_mov(bia, body), 201)
    assert [(i["sku"], Decimal(i["quantity"])) for i in mov["items"]] == [("1-P", Decimal(-3))]
    assert _saldos(bia)["1-P"]["on_hand"] == 2
    (reg,) = _auditoria(sync_engine, cenario.a, "estoque.ajustado")
    assert reg["entity_id"] == mov["id"] and reg["reason"] == "inventário de dezembro"
    assert reg["changes"]["itens"] == [{"sku": "1-P", "antes": "5.000", "depois": "2.000"}]
    igual = _ok(_mov(bia, body), 201)  # contagem bate: registra o inventário, sem itens
    assert igual["items"] == []


def test_estorno(cenario: Cenario, camiseta: dict[str, str], sync_engine: Engine) -> None:
    bia, p = cenario.bia, camiseta["1-P"]
    entrada = _entrada(bia, (p, "5"))
    estorno = _ok(bia.post(f"{M}/{entrada['id']}/reverse", json={"reason": "nota errada"}), 201)
    assert estorno["type"] == "estorno" and estorno["reverses_id"] == entrada["id"]
    assert Decimal(estorno["items"][0]["quantity"]) == -5
    assert _ok(bia.get(f"{M}/{entrada['id']}"))["reversed_by_id"] == estorno["id"]
    assert _saldos(bia)["1-P"]["on_hand"] == 0
    url = f"{M}/{entrada['id']}/reverse"
    _erro(bia.post(url, json={"reason": "de novo"}), 409, "movimento_ja_estornado")
    _erro(
        bia.post(f"{M}/{estorno['id']}/reverse", json={"reason": "xxx"}),
        409,
        "movimento_nao_estornavel",
    )
    (reg,) = _auditoria(sync_engine, cenario.a, "estoque.estornado")
    assert reg["entity_id"] == entrada["id"] and reg["changes"]["estorno_id"] == estorno["id"]

    # Estornar a entrada depois de vender a peça deixaria negativo.
    outra = _entrada(bia, (p, "2"))
    _ok(
        _mov(
            bia,
            {"type": "saida", "reason": "avaria", "items": [{"variant_id": p, "quantity": "1"}]},
        ),
        201,
    )
    _erro(bia.post(f"{M}/{outra['id']}/reverse", json={"reason": "xxx"}), 409, "saldo_insuficiente")
    _erro(
        bia.post(f"{M}/{uuid.uuid4()}/reverse", json={"reason": "xxx"}),
        404,
        "movimento_nao_encontrado",
    )


def test_quantidade_fracionada_so_em_unidade_de_medida(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    bia = cenario.bia
    r = _mov(
        bia, {"type": "entrada", "items": [{"variant_id": camiseta["1-P"], "quantity": "1.5"}]}
    )
    assert _erro(r, 422, "quantidade_fracionada")["details"] == [
        {"variant_id": camiseta["1-P"], "unit": "un"}
    ]
    _entrada(bia, (camiseta["TECIDO"], "2.750"))
    assert _saldos(bia)["2"]["on_hand"] == Decimal("2.750")  # tecido, em kg


def test_lista_de_saldos_paginada_busca_e_filtro(
    cenario: Cenario, camiseta: dict[str, str]
) -> None:
    bia = cenario.bia
    _entrada(bia, (camiseta["1-M"], "2"))
    skus: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 1} | ({"cursor": cursor} if cursor else {})
        page = _ok(bia.get(f"{S}/balances", params=params))
        skus += [i["sku"] for i in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert skus == ["1-P", "1-M", "1-G", "2"]
    item = _ok(bia.get(f"{S}/balances", params={"q": "1-M"}))["items"][0]
    assert [o["value"] for o in item["options"]] == ["M"] and item["unit"] == "un"
    assert list(_saldos(bia, only_available=True)) == ["1-M"]
    _erro(bia.get(f"{S}/balances", params={"cursor": "lixo"}), 422, "cursor_invalido")
    _erro(
        bia.get(f"{S}/balances", params={"warehouse_id": str(uuid.uuid4())}),
        404,
        "deposito_nao_encontrado",
    )


def test_historico_paginado_e_filtrado(cenario: Cenario, camiseta: dict[str, str]) -> None:
    bia, p, m = cenario.bia, camiseta["1-P"], camiseta["1-M"]
    primeiro = _entrada(bia, (p, "1"))
    _entrada(bia, (m, "1"))
    ultimo = _entrada(bia, (p, "1"), (m, "1"))
    ids: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = _ok(bia.get(M, params=params))
        ids += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert ids[0] == ultimo["id"] and ids[-1] == primeiro["id"] and len(ids) == 3
    so_p = _ok(bia.get(M, params={"variant_id": p}))["items"]
    assert [i["id"] for i in so_p] == [ultimo["id"], primeiro["id"]]
    assert so_p[0]["item_count"] == 2
    assert _ok(bia.get(M, params={"type": "saida"}))["items"] == []


# ---------- reservas ----------


def test_reserva_protege_o_disponivel_e_vira_venda(
    cenario: Cenario, camiseta: dict[str, str], settings: Settings, sync_engine: Engine
) -> None:
    bia, a, user = cenario.bia, cenario.a, cenario.ids["bia"]
    p = uuid.UUID(camiseta["1-P"])
    _entrada(bia, (str(p), "5"))
    pedido = uuid.uuid4()

    def reservar(origem: uuid.UUID, qtd: str) -> Callable[[AsyncSession], Awaitable[Any]]:
        return lambda db: service.reserve(
            db,
            uuid.UUID(a),
            source_type="pedido",
            source_id=origem,
            items={p: Decimal(qtd)},
            actor=_ator(user),
        )

    r = _servico(settings, user, a, reservar(pedido, "4"))
    assert r.status == "ativa" and r.items == {p: Decimal(4)}
    assert _saldos(bia)["1-P"] == {"on_hand": 5, "reserved": 4, "available": 1}
    assert _servico(settings, user, a, reservar(pedido, "4")).id == r.id, "mesma origem"
    with pytest.raises(service.StockError, match="saldo_insuficiente"):
        _servico(settings, user, a, reservar(uuid.uuid4(), "2"))
    saida = {
        "type": "saida",
        "reason": "avaria",
        "items": [{"variant_id": str(p), "quantity": "2"}],
    }
    _erro(_mov(bia, saida), 409, "saldo_insuficiente")  # a reserva segura a peça

    confirmada = _servico(
        settings, user, a, lambda db: service.confirm(db, uuid.UUID(a), r.id, actor=_ator(user))
    )
    assert confirmada.status == "confirmada" and confirmada.movement_id is not None
    assert _saldos(bia)["1-P"] == {"on_hand": 1, "reserved": 0, "available": 1}
    venda = _ok(bia.get(f"{M}/{confirmada.movement_id}"))
    assert (venda["type"], venda["source_type"], venda["source_id"]) == (
        "venda",
        "pedido",
        str(pedido),
    )
    de_novo = _servico(
        settings, user, a, lambda db: service.confirm(db, uuid.UUID(a), r.id, actor=_ator(user))
    )
    assert de_novo.movement_id == confirmada.movement_id, "confirmar de novo não baixa de novo"
    with pytest.raises(service.StockError, match="reserva_ja_confirmada"):
        _servico(settings, user, a, lambda db: service.release(db, uuid.UUID(a), r.id))
    _erro(
        bia.post(f"{M}/{venda['id']}/reverse", json={"reason": "xxx"}),
        409,
        "movimento_nao_estornavel",
    )


def test_reserva_vencida_nao_conta_e_e_limpa(
    cenario: Cenario, camiseta: dict[str, str], settings: Settings, sync_engine: Engine
) -> None:
    bia, a, user = cenario.bia, cenario.a, cenario.ids["bia"]
    p = uuid.UUID(camiseta["1-P"])
    _entrada(bia, (str(p), "2"))
    r = _servico(
        settings,
        user,
        a,
        lambda db: service.reserve(
            db,
            uuid.UUID(a),
            source_type="carrinho",
            source_id=uuid.uuid4(),
            items={p: Decimal(2)},
            actor=_ator(user),
            ttl=timedelta(minutes=5),
        ),
    )
    assert _saldos(bia)["1-P"]["available"] == 0
    with sync_engine.begin() as conn:  # o tempo passa
        conn.execute(
            text(
                "UPDATE stock_reservations SET expires_at = now() - interval '1 minute'"
                " WHERE id = :r"
            ),
            {"r": r.id},
        )
    assert _saldos(bia)["1-P"]["available"] == 2, "vencida deixa de contar antes da limpeza"
    assert _servico(settings, user, a, lambda db: service.expire_due(db, uuid.UUID(a))) == 1
    with pytest.raises(service.StockError, match="reserva_encerrada"):
        _servico(
            settings, user, a, lambda db: service.confirm(db, uuid.UUID(a), r.id, actor=_ator(user))
        )
    with pytest.raises(service.StockError, match="validade_invalida"):
        _servico(
            settings,
            user,
            a,
            lambda db: service.reserve(
                db,
                uuid.UUID(a),
                source_type="pedido",
                source_id=uuid.uuid4(),
                items={p: Decimal(1)},
                actor=_ator(user),
                ttl=timedelta(days=8),
            ),
        )
    liberada = _servico(
        settings,
        user,
        a,
        lambda db: service.reserve(
            db,
            uuid.UUID(a),
            source_type="pedido",
            source_id=uuid.uuid4(),
            items={p: Decimal(1)},
            actor=_ator(user),
        ),
    )
    validade = liberada.expires_at - datetime.now(UTC)
    assert timedelta(minutes=29) < validade <= timedelta(minutes=30), "padrão de 30 min"
    _servico(settings, user, a, lambda db: service.release(db, uuid.UUID(a), liberada.id))
    assert _saldos(bia)["1-P"]["available"] == 2


# ---------- concorrência ----------


def test_duas_vendas_da_ultima_peca(
    cenario: Cenario, camiseta: dict[str, str], settings: Settings
) -> None:
    """Spec 14, cenário 3: só uma das reservas simultâneas leva a última peça."""
    a, user = cenario.a, cenario.ids["bia"]
    p = uuid.UUID(camiseta["1-P"])
    _entrada(cenario.bia, (str(p), "1"))

    def tentar(_: int) -> str:
        try:
            _servico(
                settings,
                user,
                a,
                lambda db: service.reserve(
                    db,
                    uuid.UUID(a),
                    source_type="pedido",
                    source_id=uuid.uuid4(),
                    items={p: Decimal(1)},
                    actor=_ator(user),
                ),
            )
            return "ok"
        except service.StockError as e:
            return e.code

    with ThreadPoolExecutor(4) as pool:
        resultados = sorted(pool.map(tentar, range(4)))
    assert resultados == ["ok", "saldo_insuficiente", "saldo_insuficiente", "saldo_insuficiente"]
    assert _saldos(cenario.bia)["1-P"] == {"on_hand": 1, "reserved": 1, "available": 0}


def test_saidas_simultaneas_pela_api(cenario: Cenario, camiseta: dict[str, str]) -> None:
    p = camiseta["1-P"]
    _entrada(cenario.bia, (p, "1"))
    body = {"type": "saida", "reason": "avaria", "items": [{"variant_id": p, "quantity": "1"}]}
    with ThreadPoolExecutor(2) as pool:
        codigos = sorted(pool.map(lambda c: _mov(c, body).status_code, [cenario.ana, cenario.bia]))
    assert codigos == [201, 409]
    assert _saldos(cenario.bia)["1-P"]["on_hand"] == 0


# ---------- ledger, reconciliação e outra empresa ----------


def test_ledger_nao_se_altera(
    cenario: Cenario, camiseta: dict[str, str], sync_engine: Engine, app_engine: Engine
) -> None:
    _entrada(cenario.bia, (camiseta["1-P"], "5"))
    for tabela in ("stock_movements", "stock_movement_items"):
        with pytest.raises(DBAPIError, match="estorno"), sync_engine.begin() as conn:
            conn.execute(text(f"DELETE FROM {tabela}"))  # noqa: S608
        with pytest.raises(DBAPIError, match="permission denied"), app_engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": cenario.a})
            conn.execute(text(f"UPDATE {tabela} SET tenant_id = tenant_id"))  # noqa: S608


def test_reconciliacao_aponta_saldo_divergente(
    cenario: Cenario, camiseta: dict[str, str], settings: Settings, sync_engine: Engine
) -> None:
    a, user = cenario.a, cenario.ids["bia"]
    _entrada(cenario.bia, (camiseta["1-P"], "5"), (camiseta["1-M"], "2"))
    assert _servico(settings, user, a, lambda db: service.reconcile(db, uuid.UUID(a))) == []
    with sync_engine.begin() as conn:  # alguém mexeu no saldo por fora
        conn.execute(
            text("UPDATE stock_balances SET on_hand = 7 WHERE variant_id = :v"),
            {"v": camiseta["1-P"]},
        )
    (div,) = _servico(settings, user, a, lambda db: service.reconcile(db, uuid.UUID(a)))
    assert (str(div.variant_id), div.on_hand, div.ledger) == (
        camiseta["1-P"],
        Decimal(7),
        Decimal(5),
    )


def test_outra_empresa_nao_ve_nem_mexe(cenario: Cenario, camiseta: dict[str, str]) -> None:
    dani, p = cenario.dani, camiseta["1-P"]
    mov = _entrada(cenario.bia, (p, "5"))
    entrada = {"type": "entrada", "items": [{"variant_id": p, "quantity": "1"}]}
    _erro(_mov(dani, entrada), 404, "variante_nao_encontrada")
    _erro(dani.get(f"{M}/{mov['id']}"), 404, "movimento_nao_encontrado")
    _erro(
        dani.post(f"{M}/{mov['id']}/reverse", json={"reason": "xxx"}),
        404,
        "movimento_nao_encontrado",
    )
    deposito_a = mov["warehouse"]["id"]
    _erro(
        dani.get(f"{S}/balances", params={"warehouse_id": deposito_a}),
        404,
        "deposito_nao_encontrado",
    )
    assert _ok(dani.get(f"{S}/balances"))["items"] == []
    assert _ok(dani.get(M))["items"] == []
    assert _saldos(cenario.bia)["1-P"]["on_hand"] == 5


def test_rls_isola_estoque_no_banco(
    cenario: Cenario, camiseta: dict[str, str], app_engine: Engine
) -> None:
    _entrada(cenario.bia, (camiseta["1-P"], "5"))
    with app_engine.begin() as conn:
        conn.execute(
            text(
                "SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"
            ),
            {"u": cenario.ids["dani"], "t": cenario.b},
        )
        for tabela in (
            "stock_warehouses",
            "stock_balances",
            "stock_movements",
            "stock_movement_items",
        ):
            assert conn.execute(text(f"SELECT count(*) FROM {tabela}")).scalar_one() == 0  # noqa: S608
