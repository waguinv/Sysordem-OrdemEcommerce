"""Frete, parte A (SHP-001, ADR-0032) contra Postgres e Redis, com provedor falso.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import uuid
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import parse_qs, urlparse

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.db import utcnow
from sysordem_api.migrate import alembic_config
from sysordem_api.shipping import registry
from sysordem_api.shipping.provider import (
    Option,
    ProviderAuthError,
    ProviderError,
    ProviderRejected,
    QuoteRequest,
    Service,
    Tokens,
)

pytestmark = pytest.mark.integration

ACC = "/api/v1/shipping/account"
COT = "/api/v1/shipping/quotes"
CFG = "/api/v1/shipping-settings"
PED = "/api/v1/orders"
TAR = "/api/v1/fulfillment/tasks"
RETORNO = "http://localhost:3000/configuracoes/frete"
VOLUME = {"weight_grams": 800, "height_cm": 10, "width_cm": 15, "length_cm": 20}


class FakeShipper:
    name = "melhorenvio"
    label = "Melhor Envio"
    connect_mode: Literal["oauth"] = "oauth"
    live_mode = False

    def __init__(self) -> None:
        self.quotes: list[QuoteRequest] = []
        self.fail: str | None = None  # "auth", "rejected", "down"
        self.refresh_fails = False
        self.refreshed = 0

    def authorization_url(self, state: str) -> str:
        return f"https://sandbox.exemplo/oauth/authorize?state={state}"

    def _tokens(self, n: int = 0) -> Tokens:
        return Tokens(
            access_token=f"AT-secreto-{n}",
            refresh_token=f"RT-secreto-{n}",
            expires_at=utcnow() + timedelta(days=30),
            external_user_id="me-user-1",
            account_label="Ana Loja",
        )

    async def exchange_code(self, code: str) -> Tokens:
        if code != "codigo-bom":
            raise ProviderAuthError("código")
        return self._tokens()

    async def refresh(self, refresh_token: str) -> Tokens:
        if self.refresh_fails:
            raise ProviderAuthError("revogado")
        self.refreshed += 1
        return self._tokens(self.refreshed)

    async def quote(self, access_token: str, req: QuoteRequest) -> list[Option]:
        if self.fail == "auth":
            raise ProviderAuthError("401")
        if self.fail == "rejected":
            raise ProviderRejected("422")
        if self.fail == "down":
            raise ProviderError("500")
        assert access_token.startswith("AT-secreto-")
        self.quotes.append(req)
        return [
            Option("2", "SEDEX", "Correios", Decimal("52.40"), 1, 2),
            Option("3", ".Package", "Jadlog", None, None, None, "Não atende o trecho"),
            Option("1", "PAC", "Correios", Decimal("31.90"), 6, 8),
        ]

    async def services(self, access_token: str) -> list[Service]:
        if self.fail == "auth":
            raise ProviderAuthError("401")
        if self.fail == "down":
            raise ProviderError("500")
        assert access_token.startswith("AT-secreto-")
        return [
            Service("3", ".Package", "Jadlog"),
            Service("2", "SEDEX", "Correios"),
            Service("1", "PAC", "Correios"),
        ]

    async def aclose(self) -> None:
        return None


@pytest.fixture(autouse=True)
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeShipper:
    provider = FakeShipper()
    monkeypatch.setattr(registry, "make_providers", lambda cfg: [provider])
    return provider


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


def _retorno(c: TestClient, url: str, code: str = "codigo-bom") -> str:
    state = parse_qs(urlparse(url).query)["state"][0]
    r = c.get(
        "/api/v1/shipping/melhorenvio/callback",
        params={"code": code, "state": state},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    return str(r.headers["location"])


def _conectar(c: TestClient) -> None:
    url = _ok(c.post(f"{ACC}/connect", json={"provider": "melhorenvio"}))["authorization_url"]
    assert _retorno(c, url) == f"{RETORNO}?frete=conectado"


def _cotar(c: TestClient, status: int = 200, **extra: Any) -> Any:
    body = {"to_zip_code": "20040-002", "volumes": [VOLUME]} | extra
    return _ok(c.post(COT, json=body), status)


def test_sem_provedor_configurado(
    monkeypatch: pytest.MonkeyPatch,
    entrar: Callable[..., TestClient],
    make_user: Callable[..., str],
) -> None:
    monkeypatch.setattr(registry, "make_providers", lambda cfg: [])
    make_user("eva@exemplo.com", name="Eva Dona")
    eva = entrar("eva@exemplo.com")
    _ok(eva.post("/api/v1/tenants", json={"name": "Loja E", "slug": "loja-e"}), 201)
    assert _ok(eva.get("/api/v1/shipping/providers")) == []
    assert _ok(eva.get(ACC))["configured"] is False
    _erro(eva.post(f"{ACC}/connect", json={"provider": "melhorenvio"}), 409, "frete_indisponivel")
    _erro(
        eva.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}),
        409,
        "frete_indisponivel",
    )


def test_conectar_conta_e_isolamento(
    cenario: Cenario, fake: FakeShipper, sync_engine: Engine
) -> None:
    ana, bia, caio, dani = cenario.ana, cenario.bia, cenario.caio, cenario.dani
    assert _ok(caio.get("/api/v1/shipping/providers")) == [
        {"name": "melhorenvio", "label": "Melhor Envio", "connect_mode": "oauth"}
    ]
    conta = _ok(caio.get(ACC))
    assert (conta["status"], conta["configured"]) == ("desconectada", True)
    for quem in (bia, caio):  # só o dono conecta
        _erro(quem.post(f"{ACC}/connect", json={"provider": "melhorenvio"}), 403, "sem_permissao")
    _erro(ana.post(f"{ACC}/connect", json={"provider": "outro"}), 422, "provedor_indisponivel")

    url = _ok(ana.post(f"{ACC}/connect", json={"provider": "melhorenvio"}))["authorization_url"]
    assert _retorno(bia, url) == f"{RETORNO}?frete=erro&motivo=sessao_diferente"
    url = _ok(ana.post(f"{ACC}/connect", json={"provider": "melhorenvio"}))["authorization_url"]
    assert _retorno(ana, url, "codigo-ruim") == f"{RETORNO}?frete=erro&motivo=codigo_invalido"
    url = _ok(ana.post(f"{ACC}/connect", json={"provider": "melhorenvio"}))["authorization_url"]
    assert _retorno(ana, url) == f"{RETORNO}?frete=conectado"
    assert _retorno(ana, url) == f"{RETORNO}?frete=erro&motivo=estado_invalido"  # uso único

    conta = _ok(caio.get(ACC))
    assert (conta["provider"], conta["status"], conta["account_label"], conta["live_mode"]) == (
        "melhorenvio",
        "conectada",
        "Ana Loja",
        False,
    )
    assert "token" not in str(conta).lower()
    with sync_engine.connect() as conn:
        blob = conn.execute(
            text("SELECT access_token_enc, refresh_token_enc FROM shipping_accounts")
        ).one()
    assert all(b"secreto" not in bytes(b) for b in blob)  # cifrado no banco
    # A outra empresa continua sem conta.
    assert _ok(dani.get(ACC))["status"] == "desconectada"
    _ok(dani.patch(CFG, json={"origin_zip_code": "01001000"}))
    _erro(
        dani.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}),
        409,
        "conta_nao_conectada",
    )

    _erro(caio.delete(ACC), 403, "sem_permissao")
    assert ana.delete(ACC).status_code == 204
    assert ana.delete(ACC).status_code == 204  # repetir não muda nada
    assert _ok(caio.get(ACC))["status"] == "desconectada"
    with sync_engine.connect() as conn:
        acoes = (
            conn.execute(
                text(
                    "SELECT action FROM audit_log WHERE action LIKE 'frete.%' AND tenant_id = :t "
                    "ORDER BY occurred_at"
                ),
                {"t": cenario.a},
            )
            .scalars()
            .all()
        )
    assert acoes == ["frete.conta_conectada", "frete.conta_desconectada"]


def test_cotacao_livre(cenario: Cenario, fake: FakeShipper) -> None:
    ana, bia, caio = cenario.ana, cenario.bia, cenario.caio
    _erro(
        caio.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}),
        409,
        "origem_nao_configurada",
    )
    assert _ok(caio.get(CFG)) == {"origin_zip_code": None}
    _erro(caio.patch(CFG, json={"origin_zip_code": "01001000"}), 403, "sem_permissao")
    _erro(bia.patch(CFG, json={"origin_zip_code": "0100"}), 422, "dados_invalidos")
    assert _ok(bia.patch(CFG, json={"origin_zip_code": "01001-000"})) == {
        "origin_zip_code": "01001000"
    }
    _erro(
        caio.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}),
        409,
        "conta_nao_conectada",
    )
    _conectar(ana)

    out = _cotar(caio, declared_value="120.00")
    assert (out["provider"], out["live_mode"], out["from_zip_code"], out["to_zip_code"]) == (
        "melhorenvio",
        False,
        "01001000",
        "20040002",
    )
    assert [(o["service"], o["available"], o["price"]) for o in out["options"]] == [
        ("PAC", True, "31.90"),
        ("SEDEX", True, "52.40"),
        (".Package", False, None),
    ]
    assert out["options"][2]["unavailable_reason"] == "Não atende o trecho"
    req = fake.quotes[-1]
    assert (req.from_zip, req.to_zip, req.declared_value) == (
        "01001000",
        "20040002",
        Decimal("120.00"),
    )
    assert [(v.weight_grams, v.height_cm) for v in req.volumes] == [(800, 10)]

    fake.fail = "rejected"
    _erro(
        caio.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}),
        422,
        "provedor_recusou",
    )
    fake.fail = "down"
    _erro(
        caio.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}),
        502,
        "provedor_fora_do_ar",
    )
    fake.fail = "auth"
    _erro(
        caio.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}), 409, "conta_expirada"
    )
    assert _ok(caio.get(ACC))["status"] == "expirada"
    fake.fail = None
    _erro(
        caio.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}), 409, "conta_expirada"
    )
    _conectar(ana)  # conectar de novo resolve
    _cotar(caio)


def test_renova_o_token_antes_de_vencer(
    cenario: Cenario, fake: FakeShipper, sync_engine: Engine
) -> None:
    ana, caio = cenario.ana, cenario.caio
    _ok(ana.patch(CFG, json={"origin_zip_code": "01001000"}))
    _conectar(ana)

    def vence_em(dias: int) -> None:
        with sync_engine.begin() as conn:
            conn.execute(
                text("UPDATE shipping_accounts SET token_expires_at = now() + :d"),
                {"d": timedelta(days=dias)},
            )

    vence_em(3)
    _cotar(caio)
    assert fake.refreshed == 1
    _cotar(caio)  # renovado: vale 30 dias de novo
    assert fake.refreshed == 1
    vence_em(3)
    fake.refresh_fails = True
    _erro(
        caio.post(COT, json={"to_zip_code": "20040002", "volumes": [VOLUME]}), 409, "conta_expirada"
    )


@pytest.fixture
def produto(cenario: Cenario) -> str:
    bia = cenario.bia
    p = _ok(bia.post("/api/v1/products", json={"name": "Camiseta", "price": "50.00"}), 201)
    vid: str = p["variants"][0]["id"]
    entrada = {"type": "entrada", "items": [{"variant_id": vid, "quantity": "10"}]}
    _ok(
        bia.post(
            "/api/v1/stock/movements", json=entrada, headers={"Idempotency-Key": "carga-frete"}
        ),
        201,
    )
    return vid


def _pedido(c: TestClient, vid: str) -> dict[str, Any]:
    body = {"items": [{"variant_id": vid, "quantity": "2"}], "close": True}
    p = _ok(c.post(PED, json=body, headers={"Idempotency-Key": str(uuid.uuid4())}), 201)
    _ok(c.post(f"{PED}/{p['id']}/confirm", json={"payment_method": "dinheiro"}))
    return p  # type: ignore[no-any-return]


def _embalar(c: TestClient, pedido: dict[str, Any], volumes: list[dict[str, int]]) -> None:
    t = _ok(c.get(f"{PED}/{pedido['id']}/fulfillment"))
    t = _ok(c.post(f"{TAR}/{t['id']}/start-picking", json={}))
    item = t["items"][0]
    scan = {"code": item["internal_code"], "quantity": item["quantity"]}
    _ok(c.post(f"{TAR}/{t['id']}/scans", json=scan))
    _ok(c.post(f"{TAR}/{t['id']}/finish-picking"))
    _ok(c.post(f"{TAR}/{t['id']}/start-checking", json={}))
    _ok(c.post(f"{TAR}/{t['id']}/scans", json=scan))
    _ok(c.post(f"{TAR}/{t['id']}/pack", json={"packages": volumes}))


def test_cotacao_do_pedido_usa_os_volumes(
    cenario: Cenario, fake: FakeShipper, produto: str, sync_engine: Engine
) -> None:
    ana, caio, dani = cenario.ana, cenario.caio, cenario.dani
    _ok(ana.patch(CFG, json={"origin_zip_code": "01001000"}))
    _conectar(ana)
    p = _pedido(caio, produto)
    url = f"{PED}/{p['id']}/shipping-quotes"
    _erro(caio.get(url), 409, "pedido_de_retirada")
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE orders SET delivery_method = 'entrega' WHERE id = :o"), {"o": p["id"]}
        )
    _erro(caio.get(url), 409, "pedido_sem_cep")
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE orders SET ship_zip_code = '20040002' WHERE id = :o"), {"o": p["id"]}
        )
    _erro(caio.get(url), 409, "pedido_sem_volumes")
    _embalar(caio, p, [VOLUME, {"weight_grams": 300}])
    r = caio.get(url)
    _erro(r, 409, "volumes_sem_medidas")
    assert r.json()["details"] == {"volumes": [2]}
    with sync_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE fulfillment_packages SET height_cm = 5, width_cm = 5, length_cm = 5 "
                "WHERE number = 2"
            )
        )
    out = _ok(caio.get(url))
    assert out["to_zip_code"] == "20040002" and out["options"][0]["service"] == "PAC"
    req = fake.quotes[-1]
    assert [(v.weight_grams, v.length_cm) for v in req.volumes] == [(800, 20), (300, 5)]
    assert req.declared_value == Decimal("100.00")  # subtotal: 2 x 50,00
    _erro(dani.get(url), 404, "pedido_nao_encontrado")
    _erro(caio.get(f"{PED}/{uuid.uuid4()}/shipping-quotes"), 404, "pedido_nao_encontrado")


def test_migracao_0018_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _ok(cenario.ana.patch(CFG, json={"origin_zip_code": "01001000"}))
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0017")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('shipping_settings')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.ana.get(CFG)) == {"origin_zip_code": None}
