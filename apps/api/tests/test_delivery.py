"""Formas de entrega por empresa (SHP-002, ADR-0034) contra Postgres e Redis, com provedor falso.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

from collections.abc import Callable
from typing import Any

import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from test_shipping import FakeShipper, _conectar, _erro, _ok

from sysordem_api.migrate import alembic_config
from sysordem_api.shipping import registry

pytestmark = pytest.mark.integration

CFG = "/api/v1/delivery-settings"
SRV = "/api/v1/delivery-settings/carrier-services"
ZON = "/api/v1/delivery-zones"
OPC = "/api/v1/delivery-options"
ORIGEM = "/api/v1/shipping-settings"
PACOTE = {"weight_grams": 500, "height_cm": 8, "width_cm": 20, "length_cm": 25}
CENTRO = {"name": "Centro", "zip_start": "01000-000", "zip_end": "01099-999", "fee": "8.00"}


@pytest.fixture(autouse=True)
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeShipper:
    provider = FakeShipper()
    monkeypatch.setattr(registry, "make_providers", lambda cfg: [provider])
    return provider


def _config(**partes: Any) -> dict[str, Any]:
    return {
        "pickup": {"enabled": False},
        "local_delivery": {"enabled": False},
        "carrier": {"enabled": False},
        "free_shipping": {},
        "default_package": None,
    } | partes


def _opcoes(c: TestClient, **body: Any) -> Any:
    return _ok(c.post(OPC, json={"subtotal": "100.00"} | body))


def _ids(out: Any) -> list[tuple[str, str]]:
    return [
        (o["id"].split(":")[0] if o["kind"] == "entrega_propria" else o["id"], o["price"])
        for o in out["options"]
    ]


def _acoes(engine: Engine, tenant: str) -> list[str]:
    with engine.connect() as conn:
        return list(
            conn.execute(
                text(
                    "SELECT action FROM audit_log WHERE action LIKE 'entrega.%' "
                    "AND tenant_id = :t ORDER BY occurred_at"
                ),
                {"t": tenant},
            ).scalars()
        )


def test_configuracao_permissoes_e_isolamento(cenario: Cenario, sync_engine: Engine) -> None:
    bia, caio, dani = cenario.bia, cenario.caio, cenario.dani
    novo = _ok(caio.get(CFG))
    assert novo["updated_at"] is None
    assert not (novo["pickup"]["enabled"] or novo["carrier"]["enabled"])
    # Sem nada ligado, o checkout não tem opção nenhuma.
    out = _opcoes(caio, to_zip_code="01001000")
    assert (out["options"], out["carrier_status"]) == ([], "desligada")

    corpo = _config(
        pickup={
            "enabled": True,
            "instructions": " Rua das Flores, 10. Seg a sex, 9h-18h ",
            "ready_in_days": 1,
        },
        carrier={"enabled": True, "services": ["1", "2"], "extra_fee": "2.50", "extra_days": 1},
        free_shipping={"min_amount": "300.00", "applies_to": ["transportadora"]},
        default_package=PACOTE,
    )
    _erro(caio.put(CFG, json=corpo), 403, "sem_permissao")
    _erro(bia.put(CFG, json=_config(free_shipping={"min_amount": "10.00"})), 422, "dados_invalidos")
    salvo = _ok(bia.put(CFG, json=corpo))
    assert salvo["pickup"]["instructions"] == "Rua das Flores, 10. Seg a sex, 9h-18h"
    assert salvo["carrier"]["services"] == ["1", "2"]
    assert salvo["default_package"] == PACOTE
    assert salvo["updated_at"] is not None
    assert _ok(caio.get(CFG)) == salvo
    _ok(bia.put(CFG, json=corpo))  # igual: não audita de novo

    # A outra empresa não enxerga nem herda a configuração.
    assert _ok(dani.get(CFG))["updated_at"] is None
    assert _opcoes(dani, to_zip_code="01001000")["options"] == []
    with sync_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM delivery_settings")) == 1
    assert _acoes(sync_engine, cenario.a) == ["entrega.configuracao_alterada"]
    assert _acoes(sync_engine, cenario.b) == []


def test_faixas_de_cep(cenario: Cenario, sync_engine: Engine) -> None:
    bia, caio, dani = cenario.bia, cenario.caio, cenario.dani
    _erro(caio.post(ZON, json=CENTRO), 403, "sem_permissao")
    centro = _ok(bia.post(ZON, json=CENTRO), 201)
    assert (centro["zip_start"], centro["zip_end"], centro["fee"], centro["active"]) == (
        "01000000",
        "01099999",
        "8.00",
        True,
    )
    sul = _ok(
        bia.post(
            ZON,
            json={
                "name": "Zona Sul",
                "zip_start": "04000000",
                "zip_end": "04999999",
                "fee": "15.00",
                "days_min": 1,
                "days_max": 2,
            },
        ),
        201,
    )
    # Cruzar com uma faixa ativa é recusado, com a faixa que já cobre o intervalo.
    r = bia.post(
        ZON, json=CENTRO | {"name": "Outra", "zip_start": "01050000", "zip_end": "02000000"}
    )
    _erro(r, 409, "faixa_sobreposta")
    assert r.json()["details"]["id"] == centro["id"]
    _erro(bia.put(f"{ZON}/{sul['id']}", json=CENTRO | {"name": "Sul"}), 409, "faixa_sobreposta")
    # Faixa desligada não conta; ao ligar, a regra volta a valer.
    reserva = _ok(bia.post(ZON, json=CENTRO | {"name": "Reserva", "active": False}), 201)
    _erro(
        bia.put(f"{ZON}/{reserva['id']}", json=CENTRO | {"name": "Reserva"}),
        409,
        "faixa_sobreposta",
    )
    # Alterar a própria faixa não cruza com ela mesma.
    alterada = _ok(bia.put(f"{ZON}/{centro['id']}", json=CENTRO | {"fee": "9.00"}))
    assert alterada["fee"] == "9.00"

    assert [z["name"] for z in _ok(caio.get(ZON))] == ["Centro", "Reserva", "Zona Sul"]
    # Outra empresa: não vê, não altera e não apaga; e pode usar os mesmos CEPs.
    assert _ok(dani.get(ZON)) == []
    _erro(dani.put(f"{ZON}/{centro['id']}", json=CENTRO), 404, "faixa_nao_encontrada")
    _erro(dani.delete(f"{ZON}/{centro['id']}"), 404, "faixa_nao_encontrada")
    _ok(dani.post(ZON, json=CENTRO), 201)

    _erro(caio.delete(f"{ZON}/{reserva['id']}"), 403, "sem_permissao")
    assert bia.delete(f"{ZON}/{reserva['id']}").status_code == 204
    _erro(bia.delete(f"{ZON}/{reserva['id']}"), 404, "faixa_nao_encontrada")
    assert _acoes(sync_engine, cenario.a) == [
        "entrega.faixa_criada",
        "entrega.faixa_criada",
        "entrega.faixa_criada",
        "entrega.faixa_alterada",
        "entrega.faixa_removida",
    ]

    # Limite de faixas por empresa.
    with sync_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO delivery_zones (id, tenant_id, name, zip_start, zip_end, fee, "
                "days_min, days_max, active, created_at, updated_at) "
                "SELECT gen_random_uuid(), :t, 'x' || n, lpad((50000000 + n)::text, 8, '0'), "
                "lpad((50000000 + n)::text, 8, '0'), 1, 0, 0, true, now(), now() "
                "FROM generate_series(1, 98) n"
            ),
            {"t": cenario.a},
        )
    r = bia.post(ZON, json=CENTRO | {"zip_start": "90000000", "zip_end": "90000000"})
    _erro(r, 409, "limite_de_faixas")


def test_opcoes_com_tudo_ligado(cenario: Cenario, fake: FakeShipper) -> None:
    ana, bia, caio = cenario.ana, cenario.bia, cenario.caio
    _ok(bia.post(ZON, json=CENTRO), 201)
    _ok(bia.patch(ORIGEM, json={"origin_zip_code": "01001000"}))
    _conectar(ana)
    _ok(
        bia.put(
            CFG,
            json=_config(
                pickup={"enabled": True, "instructions": "Rua A, 1", "ready_in_days": 0},
                local_delivery={"enabled": True},
                carrier={
                    "enabled": True,
                    "services": ["1", "2"],
                    "extra_fee": "2.50",
                    "extra_days": 1,
                },
                free_shipping={
                    "min_amount": "300.00",
                    "applies_to": ["entrega_propria", "transportadora"],
                },
                default_package=PACOTE,
            ),
        )
    )

    out = _opcoes(caio, to_zip_code="01001-000")
    assert (out["carrier_status"], out["live_mode"], out["to_zip_code"]) == (
        "ok",
        False,
        "01001000",
    )
    assert _ids(out) == [
        ("retirada", "0.00"),
        ("zona", "8.00"),
        ("melhorenvio:1", "34.40"),  # 31,90 + 2,50 de acréscimo
        ("melhorenvio:2", "54.90"),
    ]  # o serviço 3 (Jadlog) não atende e não foi escolhido pela loja
    pac = out["options"][2]
    assert (pac["label"], pac["company"], pac["days_min"], pac["days_max"]) == (
        "PAC",
        "Correios",
        7,
        9,
    )
    assert out["options"][0]["instructions"] == "Rua A, 1"
    req = fake.quotes[-1]  # sem volumes: cotou com o pacote padrão; valor declarado = subtotal
    assert [(v.weight_grams, v.length_cm) for v in req.volumes] == [(500, 25)]
    assert str(req.declared_value) == "100.00"

    # Com volumes medidos, usa os volumes.
    vol = {"weight_grams": 2000, "height_cm": 20, "width_cm": 30, "length_cm": 40}
    _opcoes(caio, to_zip_code="01001000", volumes=[vol, vol])
    assert [v.weight_grams for v in fake.quotes[-1].volumes] == [2000, 2000]

    # Frete grátis a partir de 300: zona e a transportadora mais barata.
    gratis = _opcoes(caio, to_zip_code="01001000", subtotal="300.00")
    assert _ids(gratis) == [
        ("retirada", "0.00"),
        ("zona", "0.00"),
        ("melhorenvio:1", "0.00"),
        ("melhorenvio:2", "54.90"),
    ]
    assert gratis["options"][2]["original_price"] == "34.40"

    # Fora de qualquer faixa: sem entrega própria. Sem CEP: só retirada.
    assert [i for i, _ in _ids(_opcoes(caio, to_zip_code="20040002"))] == [
        "retirada",
        "melhorenvio:1",
        "melhorenvio:2",
    ]
    sem_cep = _opcoes(caio)
    assert (_ids(sem_cep), sem_cep["carrier_status"]) == ([("retirada", "0.00")], "sem_cep")


def test_transportadora_com_problema_nao_derruba_as_outras(
    cenario: Cenario, fake: FakeShipper
) -> None:
    ana, bia, caio, dani = cenario.ana, cenario.bia, cenario.caio, cenario.dani
    _ok(bia.post(ZON, json=CENTRO), 201)
    base = _config(
        pickup={"enabled": True},
        local_delivery={"enabled": True},
        carrier={"enabled": True},
    )
    _ok(bia.put(CFG, json=base))

    def status() -> tuple[str, list[str]]:
        out = _opcoes(caio, to_zip_code="01001000")
        return out["carrier_status"], [o["kind"] for o in out["options"]]

    outras = ["retirada", "entrega_propria"]
    assert status() == ("sem_pacote", outras)
    _ok(bia.put(CFG, json=base | {"default_package": PACOTE}))
    assert status() == ("origem_nao_configurada", outras)
    _ok(bia.patch(ORIGEM, json={"origin_zip_code": "01001000"}))
    assert status() == ("conta_nao_conectada", outras)
    _erro(caio.get(SRV), 409, "conta_nao_conectada")
    _conectar(ana)
    assert status()[0] == "ok"

    # Serviços da conta conectada, para a loja escolher.
    servicos = _ok(caio.get(SRV))
    assert (servicos["provider"], servicos["live_mode"]) == ("melhorenvio", False)
    assert [(s["company"], s["service"]) for s in servicos["services"]] == [
        ("Correios", "PAC"),
        ("Correios", "SEDEX"),
        ("Jadlog", ".Package"),
    ]
    _erro(dani.get(SRV), 409, "conta_nao_conectada")  # a conta de A não serve para B

    fake.fail = "down"
    assert status() == ("provedor_fora_do_ar", outras)
    _erro(caio.get(SRV), 502, "provedor_fora_do_ar")
    fake.fail = "rejected"
    assert status() == ("provedor_recusou", outras)
    fake.fail = "auth"
    assert status() == ("conta_expirada", outras)
    fake.fail = None
    assert status() == ("conta_expirada", outras)  # vencida até conectar de novo
    _erro(caio.get(SRV), 409, "conta_expirada")


def test_sem_provedor_na_plataforma(
    monkeypatch: pytest.MonkeyPatch,
    entrar: Callable[..., TestClient],
    make_user: Callable[..., str],
) -> None:
    monkeypatch.setattr(registry, "make_providers", lambda cfg: [])
    make_user("eva@exemplo.com", name="Eva Dona")
    eva = entrar("eva@exemplo.com")  # a API sobe agora, sem provedor
    _ok(eva.post("/api/v1/tenants", json={"name": "Loja E", "slug": "loja-e"}), 201)
    corpo = _config(pickup={"enabled": True}, carrier={"enabled": True}, default_package=PACOTE)
    _ok(eva.put(CFG, json=corpo))
    out = _opcoes(eva, to_zip_code="01001000")
    assert (out["carrier_status"], _ids(out)) == ("frete_indisponivel", [("retirada", "0.00")])
    _erro(eva.get(SRV), 409, "frete_indisponivel")


def test_migracao_0019_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _ok(cenario.bia.post(ZON, json=CENTRO), 201)
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0018")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('delivery_zones')")) is None
            assert conn.scalar(text("SELECT to_regclass('delivery_settings')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.caio.get(ZON)) == []
