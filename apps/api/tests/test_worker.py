"""Rotinas do worker contra Postgres e Redis (ADR-0024): vencimentos em todas as empresas,
cada uma com o próprio RLS, e a política que só deixa listar as empresas.

Cenário do conftest: bia (administradora de A), dani (dona de B, outra empresa).
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy import Engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sysordem_api import jobs, worker
from sysordem_api.config import Settings
from sysordem_api.db import make_engine, make_sessionmaker

pytestmark = pytest.mark.integration


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _pedido(c: TestClient) -> dict[str, Any]:
    """Produto com estoque e um pedido fechado (reserva feita) na empresa de `c`."""
    p = _ok(c.post("/api/v1/products", json={"name": "Camiseta", "price": "50.00"}), 201)
    vid = p["variants"][0]["id"]
    entrada = {"type": "entrada", "items": [{"variant_id": vid, "quantity": "10"}]}
    key = {"Idempotency-Key": f"carga-{uuid.uuid4()}"}
    _ok(c.post("/api/v1/stock/movements", json=entrada, headers=key), 201)
    body = {"items": [{"variant_id": vid, "quantity": "2"}], "close": True}
    r = c.post("/api/v1/orders", json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    return _ok(r, 201)  # type: ignore[no-any-return]


def _rodar(
    settings: Settings,
    fn: Callable[[async_sessionmaker[AsyncSession], Redis], Awaitable[Any]],
) -> Any:
    """Roda como o worker roda: papel da API (sujeito ao RLS) e Redis de verdade."""

    async def go() -> Any:
        engine = make_engine(settings.database_url.get_secret_value())
        redis = Redis.from_url(settings.redis_url.get_secret_value())
        try:
            return await fn(make_sessionmaker(engine), redis)
        finally:
            await redis.aclose()
            await engine.dispose()

    return asyncio.run(go())


def _vencer(engine: Engine, sql: str, order_id: str) -> None:
    with engine.begin() as conn:  # dono do banco: adianta o relógio do cenário
        conn.execute(text(sql), {"o": order_id})


def _status(engine: Engine, order_id: str) -> tuple[str, str]:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT o.status, r.status FROM orders o"
                " JOIN stock_reservations r ON r.id = o.reservation_id WHERE o.id = :o"
            ),
            {"o": order_id},
        ).one()
    return str(row[0]), str(row[1])


def test_vencimentos_em_todas_as_empresas_uma_rodada_por_intervalo(
    cenario: Cenario, settings: Settings, sync_engine: Engine
) -> None:
    vencido = _pedido(cenario.bia)  # empresa A: pedido vencido
    em_dia = _pedido(cenario.bia)  # empresa A: ainda no prazo
    reserva = _pedido(cenario.dani)  # empresa B: só a reserva passou da validade
    _vencer(
        sync_engine,
        "UPDATE orders SET expires_at = now() - interval '1 minute' WHERE id = :o",
        vencido["id"],
    )
    _vencer(
        sync_engine,
        "UPDATE stock_reservations SET expires_at = now() - interval '1 minute'"
        " WHERE id = (SELECT reservation_id FROM orders WHERE id = :o)",
        reserva["id"],
    )

    primeiro = _rodar(settings, lambda m, r: worker.tick(m, r, 60))
    segundo = _rodar(settings, lambda m, r: worker.tick(m, r, 60))  # outro worker, mesmo minuto
    assert primeiro is not None
    assert (primeiro.tenants, primeiro.orders, primeiro.reservations, primeiro.failures) == (
        2,
        1,
        1,
        0,
    )
    assert segundo is None

    assert _status(sync_engine, vencido["id"])[0] == "cancelado"
    assert _status(sync_engine, vencido["id"])[1] != "ativa"  # reserva liberada
    assert _status(sync_engine, em_dia["id"]) == ("aguardando_pagamento", "ativa")
    assert _status(sync_engine, reserva["id"]) == ("aguardando_pagamento", "vencida")
    with sync_engine.connect() as conn:
        evento = conn.execute(
            text(
                "SELECT reason, created_by FROM order_events"
                " WHERE order_id = :o AND to_status = 'cancelado'"
            ),
            {"o": vencido["id"]},
        ).one()
    assert (evento[0], evento[1]) == ("Prazo de pagamento vencido", None)
    saldo = _ok(cenario.bia.get("/api/v1/stock/balances"))["items"]
    assert sum(float(i["reserved"]) for i in saldo) == 2  # só o pedido em dia segura estoque

    # Sem trava (rodada direta): nada mais a fazer.
    de_novo = _rodar(settings, lambda m, r: jobs.expire_due(m))
    assert (de_novo.orders, de_novo.reservations, de_novo.changed) == (0, 0, False)


def test_politica_do_worker_so_libera_a_lista_de_empresas(
    cenario: Cenario, app_engine: Engine
) -> None:
    _pedido(cenario.bia)
    with app_engine.begin() as conn:  # papel da API, sem empresa nem usuário
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0
        conn.execute(text("SELECT set_config('app.rotina_sistema', 'on', true)"))
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 2
        # Só leitura da lista: os dados das empresas continuam fechados.
        assert conn.execute(text("SELECT count(*) FROM orders")).scalar_one() == 0
        assert conn.execute(text("SELECT count(*) FROM products")).scalar_one() == 0
        alterou = conn.execute(text("UPDATE tenants SET name = 'x' RETURNING id")).all()
        assert alterou == []
    with app_engine.connect() as conn:  # a liberação não sobrevive à transação
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0
