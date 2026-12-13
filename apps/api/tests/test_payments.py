"""Pagamentos (PAY-001, ADR-0023) contra Postgres e Redis, com um provedor falso no lugar do
Mercado Pago (mesmos formatos; a assinatura do webhook usa a verificação real).

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import base64
import hashlib
import hmac
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.migrate import alembic_config
from sysordem_api.payments import registry
from sysordem_api.payments.mercadopago import verify_signature
from sysordem_api.payments.provider import (
    CardRequest,
    Charge,
    PixRequest,
    ProviderAuthError,
    ProviderError,
    Tokens,
)

pytestmark = pytest.mark.integration

SECRET = "segredo-webhook-teste"
PED = "/api/v1/orders"
ACC = "/api/v1/payments/account"
RETORNO = "http://localhost:3000/configuracoes/pagamentos"


class FakeProvider:
    """Provedor falso com o comportamento documentado do Mercado Pago."""

    name = "mercadopago"
    label = "Mercado Pago"
    methods = ("pix", "cartao_credito")
    connect_mode = "oauth"

    def __init__(self) -> None:
        self.charges: dict[str, Charge] = {}
        self.requests: list[PixRequest] = []
        self.card_requests: list[CardRequest] = []
        self.public_key: str | None = "APP_USR-publica"
        self.refunds: list[tuple[str, str]] = []
        self.down = False
        self.challenge: str | None = None
        self.verifier: str | None = None

    def authorization_url(self, state: str, code_challenge: str) -> str:
        self.challenge = code_challenge
        return f"https://auth.teste/authorization?state={state}"

    async def exchange_code(self, code: str, code_verifier: str) -> Tokens:
        if code != "codigo-bom":
            raise ProviderAuthError("invalid_grant")
        self.verifier = code_verifier
        return Tokens(
            access_token="APP_USR-acesso",
            refresh_token="TG-renova",
            expires_at=datetime.now(UTC) + timedelta(days=180),
            external_user_id="987",
            live_mode=False,
            account_label="LOJA_TESTE",
            public_key=self.public_key,
        )

    async def refresh(self, refresh_token: str) -> Tokens:
        raise ProviderAuthError("não usado nestes testes")

    async def create_pix(self, access_token: str, req: PixRequest) -> Charge:
        assert access_token == "APP_USR-acesso"
        if self.down:
            raise ProviderError("fora do ar")
        self.requests.append(req)
        ref = f"ORD{uuid.uuid4().hex[:20].upper()}"
        self.charges[ref] = Charge(ref, "pendente", None, "00020126pix", "iVBOR", "https://t")
        return self.charges[ref]

    async def create_card(self, access_token: str, req: CardRequest) -> Charge:
        """Token começando com `aprova`, `recusa` ou `analise` decide o resultado. Mesma chave
        de idempotência devolve a mesma order (como no Mercado Pago)."""
        assert access_token == "APP_USR-acesso"
        if self.down:
            raise ProviderError("fora do ar")
        self.card_requests.append(req)
        ref = f"ORDC{hashlib.sha256(req.idempotency_key.encode()).hexdigest()[:20].upper()}"
        if ref not in self.charges:
            if req.token.startswith("aprova"):
                self.charges[ref] = Charge(ref, "aprovado", req.amount)
            elif req.token.startswith("recusa"):
                self.charges[ref] = Charge(ref, "falhou", failure_reason="saldo_insuficiente")
            else:
                self.charges[ref] = Charge(ref, "pendente")
        return self.charges[ref]

    async def get_charge(self, access_token: str, ref: str) -> Charge:
        if self.down:
            raise ProviderError("fora do ar")
        return self.charges[ref]

    async def refund(self, access_token: str, ref: str, idempotency_key: str) -> Charge:
        if self.down:
            raise ProviderError("fora do ar")
        self.refunds.append((ref, idempotency_key))
        self.charges[ref] = replace(self.charges[ref], status="estornado")
        return self.charges[ref]

    def verify_webhook(
        self, x_signature: str, x_request_id: str, data_id: str, now: datetime
    ) -> bool:
        return verify_signature(SECRET, x_signature, x_request_id, data_id, now)

    async def aclose(self) -> None:
        return None

    def pay(self, ref: str, amount: str | None = None) -> None:
        c = self.charges[ref]
        self.charges[ref] = replace(c, status="aprovado", paid_amount=Decimal(amount or "0"))


@pytest.fixture(autouse=True)
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    provider = FakeProvider()
    monkeypatch.setattr(registry, "make_providers", lambda cfg: [provider])
    return provider


@pytest.fixture
def produto(cenario: Cenario) -> str:
    """Camiseta a 50,00 com 10 em estoque. Devolve o variant_id."""
    bia = cenario.bia
    p = _ok(bia.post("/api/v1/products", json={"name": "Camiseta", "price": "50.00"}), 201)
    vid: str = p["variants"][0]["id"]
    entrada = {"type": "entrada", "items": [{"variant_id": vid, "quantity": "10"}]}
    _ok(
        bia.post(
            "/api/v1/stock/movements",
            json=entrada,
            headers={"Idempotency-Key": "carga-inicial-pagamentos"},
        ),
        201,
    )
    return vid


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


def _pedido(c: TestClient, vid: str, qtd: str = "2") -> dict[str, Any]:
    body = {"items": [{"variant_id": vid, "quantity": qtd}], "close": True}
    r = c.post(PED, json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    return _ok(r, 201)  # type: ignore[no-any-return]


def _estado(url: str) -> str:
    return parse_qs(urlparse(url).query)["state"][0]


def _retorno(c: TestClient, state: str, code: str = "codigo-bom") -> str:
    r = c.get(
        "/api/v1/payments/mercadopago/callback",
        params={"code": code, "state": state},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    return str(r.headers["location"])


def _conectar(c: TestClient) -> None:
    url = _ok(c.post(f"{ACC}/connect", json={"provider": "mercadopago"}))["authorization_url"]
    assert _retorno(c, _estado(url)) == f"{RETORNO}?mp=conectado"


def _cobrar(c: TestClient, pedido: dict[str, Any], status: int = 201) -> dict[str, Any]:
    r = c.post(f"{PED}/{pedido['id']}/payments", json={"payer_email": "cliente@exemplo.com"})
    return _ok(r, status)  # type: ignore[no-any-return]


def _aviso(
    c: TestClient, ref: str, request_id: str | None = None, secret: str = SECRET
) -> httpx.Response:
    rid = request_id or str(uuid.uuid4())
    ts = int(time.time())
    manifest = f"id:{ref.lower()};request-id:{rid};ts:{ts};"
    v1 = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return c.post(
        "/api/v1/webhooks/mercadopago",
        params={"data.id": ref},
        json={"type": "order", "action": "order.processed", "data": {"id": ref}},
        headers={"x-signature": f"ts={ts},v1={v1}", "x-request-id": rid},
    )


def _cobrancas(c: TestClient, pedido: dict[str, Any]) -> list[dict[str, Any]]:
    return _ok(c.get(f"{PED}/{pedido['id']}/payments"))  # type: ignore[no-any-return]


def _ref(engine: Engine, payment_id: str) -> str:
    with engine.connect() as conn:
        return str(
            conn.execute(
                text("SELECT provider_ref FROM payments WHERE id = :p"), {"p": payment_id}
            ).scalar_one()
        )


def _saldo(c: TestClient) -> tuple[Decimal, Decimal]:
    item = _ok(c.get("/api/v1/stock/balances"))["items"][0]
    return Decimal(item["on_hand"]), Decimal(item["reserved"])


# ---------- conta ----------


def test_loja_escolhe_e_conecta_o_provedor_em_um_clique(
    cenario: Cenario, fake: FakeProvider, sync_engine: Engine
) -> None:
    ana, bia, caio, dani = cenario.ana, cenario.bia, cenario.caio, cenario.dani
    _erro(caio.get(ACC), 403, "sem_permissao")
    conta = _ok(bia.get(ACC))
    assert (conta["status"], conta["provider"], conta["configured"]) == (
        "desconectada",
        None,
        True,
    )
    assert _ok(bia.get("/api/v1/payments/providers")) == [
        {
            "name": "mercadopago",
            "label": "Mercado Pago",
            "methods": ["pix", "cartao_credito"],
            "connect_mode": "oauth",
        }
    ]
    _erro(bia.post(f"{ACC}/connect", json={"provider": "mercadopago"}), 403, "sem_permissao")
    _erro(ana.post(f"{ACC}/connect", json={"provider": "asaas"}), 422, "provedor_indisponivel")

    url = _ok(ana.post(f"{ACC}/connect", json={"provider": "mercadopago"}))["authorization_url"]
    assert _retorno(bia, _estado(url)).endswith("mp=erro&motivo=sessao_diferente")
    url = _ok(ana.post(f"{ACC}/connect", json={"provider": "mercadopago"}))["authorization_url"]
    assert _retorno(ana, _estado(url), "codigo-ruim").endswith("motivo=codigo_invalido")

    url = _ok(ana.post(f"{ACC}/connect", json={"provider": "mercadopago"}))["authorization_url"]
    assert _retorno(ana, _estado(url)) == f"{RETORNO}?mp=conectado"
    assert _retorno(ana, _estado(url)).endswith("motivo=estado_invalido")  # uso único
    # PKCE: o desafio enviado é o SHA-256 do verificador usado na troca.
    assert fake.verifier is not None
    digest = hashlib.sha256(fake.verifier.encode()).digest()
    assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == fake.challenge

    conta = _ok(bia.get(ACC))
    assert (conta["status"], conta["provider"], conta["account_label"], conta["live_mode"]) == (
        "conectada",
        "mercadopago",
        "LOJA_TESTE",
        False,
    )
    assert conta["connected_by"] == cenario.ids["ana"]
    assert _ok(dani.get(ACC))["status"] == "desconectada"  # outra empresa
    with sync_engine.connect() as conn:
        access, refresh = conn.execute(
            text("SELECT access_token_enc, refresh_token_enc FROM payment_accounts")
        ).one()
        acao = conn.execute(
            text("SELECT count(*) FROM audit_log WHERE action = 'pagamento.conta_conectada'")
        ).scalar_one()
    assert b"APP_USR" not in bytes(access) and b"TG-" not in bytes(refresh)  # cifrados
    assert acao == 1


# ---------- cobrança e webhook ----------


def test_pix_confirma_o_pedido_pelo_webhook(
    cenario: Cenario,
    produto: str,
    fake: FakeProvider,
    client: TestClient,
    sync_engine: Engine,
    app_engine: Engine,
) -> None:
    ana, caio, dani = cenario.ana, cenario.caio, cenario.dani
    p = _pedido(caio, produto)
    _erro(caio.post(f"{PED}/{p['id']}/payments", json={}), 409, "conta_nao_conectada")
    _conectar(ana)
    _erro(caio.post(f"{PED}/{p['id']}/payments", json={}), 422, "email_pagador_obrigatorio")
    pix = _cobrar(caio, p)
    assert (pix["status"], pix["amount"], pix["provider"], pix["live_mode"]) == (
        "pendente",
        "100.00",
        "mercadopago",
        False,
    )
    assert pix["pix"]["qr_code"] == "00020126pix"
    assert pix["expires_at"] == p["expires_at"]
    assert _cobrar(caio, p, 200)["id"] == pix["id"]  # mesmo Pix, sem cobrar de novo
    assert len(fake.requests) == 1
    req = fake.requests[0]
    assert (req.amount, req.external_reference, req.idempotency_key) == (
        Decimal("100.00"),
        f"pedido-{p['number']}",
        pix["id"],
    )
    assert 1 <= req.expires_in_minutes <= 24 * 60
    _erro(dani.get(f"{PED}/{p['id']}/payments"), 404, "pedido_nao_encontrado")

    ref = _ref(sync_engine, pix["id"])
    # RLS: sem empresa, o papel da API só enxerga a cobrança cujo id o aviso informou.
    with app_engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM payments")).scalar_one() == 0
        conn.execute(text("SELECT set_config('app.provider_ref', :r, true)"), {"r": ref})
        assert conn.execute(text("SELECT count(*) FROM payments")).scalar_one() == 1
        assert conn.execute(text("SELECT count(*) FROM payment_accounts")).scalar_one() == 0

    assert _aviso(client, ref, secret="falsificado").status_code == 401
    assert _aviso(client, ref).status_code == 200  # ainda pendente: nada muda
    assert _ok(caio.get(f"{PED}/{p['id']}"))["status"] == "aguardando_pagamento"

    fake.pay(ref, "100.00")
    rid = str(uuid.uuid4())
    assert _aviso(client, ref, rid).status_code == 200
    pedido = _ok(caio.get(f"{PED}/{p['id']}"))
    assert (pedido["status"], pedido["payment_method"]) == ("confirmado", "pix")
    assert _saldo(caio) == (Decimal("8"), Decimal("0"))
    [cobranca] = _cobrancas(caio, p)
    assert (cobranca["status"], cobranca["pix"]) == ("aprovado", None)
    assert cobranca["paid_at"] is not None
    # Repetido (mesmo aviso) ou outro aviso da mesma cobrança: não baixa de novo.
    assert _aviso(client, ref, rid).status_code == 200
    assert _aviso(client, ref).status_code == 200
    assert _saldo(caio) == (Decimal("8"), Decimal("0"))
    with sync_engine.connect() as conn:
        origens = (
            conn.execute(text("SELECT action FROM audit_log WHERE origin = 'webhook'"))
            .scalars()
            .all()
        )
    assert sorted(origens) == ["pagamento.atualizado", "pedido.confirmado"]


def test_valor_diferente_nao_confirma(
    cenario: Cenario, produto: str, fake: FakeProvider, client: TestClient, sync_engine: Engine
) -> None:
    _conectar(cenario.ana)
    p = _pedido(cenario.caio, produto)
    pix = _cobrar(cenario.caio, p)
    ref = _ref(sync_engine, pix["id"])
    fake.pay(ref, "99.99")
    assert _aviso(client, ref).status_code == 200
    assert _cobrancas(cenario.caio, p)[0]["status"] == "falhou"
    assert _ok(cenario.caio.get(f"{PED}/{p['id']}"))["status"] == "aguardando_pagamento"


def test_pago_depois_de_cancelar_devolve_sozinho(
    cenario: Cenario, produto: str, fake: FakeProvider, client: TestClient, sync_engine: Engine
) -> None:
    bia, caio = cenario.bia, cenario.caio
    _conectar(cenario.ana)
    p = _pedido(caio, produto)
    pix = _cobrar(caio, p)
    _ok(bia.post(f"{PED}/{p['id']}/cancel", json={"reason": "Cliente desistiu"}))
    assert _cobrancas(caio, p)[0]["status"] == "cancelado"
    ref = _ref(sync_engine, pix["id"])
    fake.pay(ref, "100.00")  # o cliente pagou mesmo assim
    assert _aviso(client, ref).status_code == 200
    cobranca = _cobrancas(caio, p)[0]
    assert cobranca["status"] == "estornado"
    assert fake.refunds == [(ref, f"estorno-{pix['id']}")]
    assert _ok(caio.get(f"{PED}/{p['id']}"))["status"] == "cancelado"


def test_cancelar_pedido_pago_pede_a_devolucao_e_permite_repetir(
    cenario: Cenario, produto: str, fake: FakeProvider, client: TestClient, sync_engine: Engine
) -> None:
    bia, caio = cenario.bia, cenario.caio
    _conectar(cenario.ana)
    p = _pedido(caio, produto)
    pix = _cobrar(caio, p)
    ref = _ref(sync_engine, pix["id"])
    fake.pay(ref, "100.00")
    assert _aviso(client, ref).status_code == 200
    url = f"{PED}/{p['id']}/payments/{pix['id']}/refund"
    _erro(bia.post(url, json={"reason": "Antes de cancelar"}), 409, "pedido_nao_cancelado")

    fake.down = True  # devolução automática falha: fica pedida
    _ok(bia.post(f"{PED}/{p['id']}/cancel", json={"reason": "Peça com defeito"}))
    assert _cobrancas(caio, p)[0]["status"] == "estorno_solicitado"
    assert _saldo(caio) == (Decimal("10"), Decimal("0"))  # venda estornada no estoque
    _erro(bia.post(url, json={"reason": "Repetir"}), 502, "provedor_fora_do_ar")

    fake.down = False
    _erro(caio.post(url, json={"reason": "Repetir"}), 403, "sem_permissao")
    _erro(bia.post(url, json={}), 422, "dados_invalidos")
    devolvido = _ok(bia.post(url, json={"reason": "Repetir"}))
    assert (devolvido["status"], devolvido["refunded_at"] is not None) == ("estornado", True)
    _erro(bia.post(url, json={"reason": "De novo"}), 409, "pagamento_nao_devolvivel")
    outro = f"{PED}/{p['id']}/payments/{uuid.uuid4()}/refund"
    _erro(bia.post(outro, json={"reason": "Nada"}), 404, "pagamento_nao_encontrado")


def test_provedor_fora_do_ar_e_desconectar(
    cenario: Cenario, produto: str, fake: FakeProvider, client: TestClient, sync_engine: Engine
) -> None:
    ana, bia, caio = cenario.ana, cenario.bia, cenario.caio
    _conectar(ana)
    p = _pedido(caio, produto)
    fake.down = True
    _erro(
        caio.post(f"{PED}/{p['id']}/payments", json={"payer_email": "c@e.com"}),
        502,
        "provedor_fora_do_ar",
    )
    assert _cobrancas(caio, p) == []  # nada gravado
    fake.down = False
    pix = _cobrar(caio, p)

    _erro(bia.delete(ACC), 403, "sem_permissao")
    assert ana.delete(ACC).status_code == 204
    assert ana.delete(ACC).status_code == 204  # repetir não muda nada
    assert _ok(bia.get(ACC))["status"] == "desconectada"
    assert _cobrancas(caio, p)[0]["status"] == "cancelado"
    _erro(caio.post(f"{PED}/{p['id']}/payments", json={}), 409, "conta_nao_conectada")
    # Aviso de cobrança de conta desconectada: recebido e ignorado.
    ref = _ref(sync_engine, pix["id"])
    fake.pay(ref, "100.00")
    assert _aviso(client, ref).status_code == 200
    assert _ok(caio.get(f"{PED}/{p['id']}"))["status"] == "aguardando_pagamento"


def test_webhook_de_provedor_desconhecido_ou_sem_cobranca(client: TestClient) -> None:
    r = client.post("/api/v1/webhooks/asaas", json={"type": "order"})
    assert r.status_code == 401
    assert _aviso(client, "ORD01NAOEXISTE").status_code == 200
    outro = client.post(
        "/api/v1/webhooks/mercadopago", params={"data.id": "x"}, json={"type": "payment"}
    )
    assert outro.status_code == 401  # sem assinatura


# ---------- cartão (PAY-002, ADR-0029) ----------


def _cartao(
    c: TestClient, pedido: dict[str, Any], token: str, parcelas: int = 1, status: int = 201
) -> dict[str, Any]:
    body = {
        "method": "cartao_credito",
        "payer_email": "cliente@exemplo.com",
        "payer_cpf": "12345678909",
        "card": {"token": token, "payment_method_id": "visa", "installments": parcelas},
    }
    return _ok(c.post(f"{PED}/{pedido['id']}/payments", json=body), status)  # type: ignore[no-any-return]


def test_cartao_aprovado_confirma_na_hora_e_cancela_o_pix(
    cenario: Cenario, produto: str, fake: FakeProvider, client: TestClient, sync_engine: Engine
) -> None:
    ana, caio, dani = cenario.ana, cenario.caio, cenario.dani
    cfg = "/api/v1/payments/checkout-config"
    assert _ok(caio.get(cfg))["methods"] == []  # sem conta conectada
    _conectar(ana)
    assert _ok(caio.get(cfg)) == {
        "provider": "mercadopago",
        "methods": ["pix", "cartao_credito"],
        "public_key": "APP_USR-publica",
        "max_installments": 12,
        "live_mode": False,
    }
    assert _ok(dani.get(cfg))["public_key"] is None  # outra empresa

    p = _pedido(caio, produto)
    pix = _cobrar(caio, p)
    token = "aprova-" + uuid.uuid4().hex
    pago = _cartao(caio, p, token, 3)
    assert (pago["status"], pago["method"], pago["card"], pago["pix"]) == (
        "aprovado",
        "cartao_credito",
        {"brand": "visa", "installments": 3},
        None,
    )
    pedido = _ok(caio.get(f"{PED}/{p['id']}"))
    assert (pedido["status"], pedido["payment_method"]) == ("confirmado", "cartao_credito")
    assert _saldo(caio) == (Decimal("8"), Decimal("0"))
    # Mesmo token de novo (clique duplo): a mesma cobrança, sem cobrar duas vezes.
    assert _cartao(caio, p, token, 3, 200)["id"] == pago["id"]
    assert len(fake.card_requests) == 1
    req = fake.card_requests[0]
    assert (req.amount, req.brand, req.installments, req.payer_cpf) == (
        Decimal("100.00"),
        "visa",
        3,
        "12345678909",
    )
    assert req.idempotency_key == pago["id"]
    cobrancas = {x["id"]: x for x in _cobrancas(caio, p)}
    assert cobrancas[pix["id"]]["status"] == "cancelado"  # o Pix pendente saiu
    with sync_engine.connect() as conn:
        linhas = conn.execute(text("SELECT row_to_json(p)::text FROM payments p")).scalars().all()
        auditoria = conn.execute(text("SELECT changes::text FROM audit_log")).scalars().all()
    assert all(token not in x and "12345678909" not in x for x in [*linhas, *auditoria])

    # O cliente pagou o Pix mesmo assim: pago em dobro, o Pix é devolvido sozinho.
    ref = _ref(sync_engine, pix["id"])
    fake.pay(ref, "100.00")
    assert _aviso(client, ref).status_code == 200
    cobrancas = {x["id"]: x for x in _cobrancas(caio, p)}
    assert cobrancas[pix["id"]]["status"] == "estornado"
    assert cobrancas[pago["id"]]["status"] == "aprovado"
    assert fake.refunds == [(ref, f"estorno-{pix['id']}")]
    assert _saldo(caio) == (Decimal("8"), Decimal("0"))  # não baixa de novo

    # Token usado em outro pedido.
    outro = _pedido(caio, produto, "1")
    r = caio.post(
        f"{PED}/{outro['id']}/payments",
        json={
            "method": "cartao_credito",
            "payer_email": "c@e.com",
            "card": {"token": token, "payment_method_id": "visa"},
        },
    )
    _erro(r, 409, "token_ja_usado")


def test_cartao_recusado_analise_e_limite_de_tentativas(
    cenario: Cenario, produto: str, fake: FakeProvider, client: TestClient, sync_engine: Engine
) -> None:
    ana, caio = cenario.ana, cenario.caio
    _conectar(ana)
    p = _pedido(caio, produto)
    url = f"{PED}/{p['id']}/payments"
    sem_cartao = {"method": "cartao_credito", "payer_email": "c@e.com"}
    _erro(caio.post(url, json=sem_cartao), 422, "dados_invalidos")
    pix_com_cartao = {"card": {"token": "aprova-xxxxxx", "payment_method_id": "visa"}}
    _erro(caio.post(url, json=pix_com_cartao), 422, "dados_invalidos")
    treze = {**sem_cartao, "card": {"token": "aprova-y1234", "payment_method_id": "visa"}}
    treze["card"]["installments"] = 13  # type: ignore[index]
    _erro(caio.post(url, json=treze), 422, "dados_invalidos")

    pix = _cobrar(caio, p)
    recusado = _cartao(caio, p, "recusa-" + uuid.uuid4().hex)
    assert (recusado["status"], recusado["failure_reason"]) == ("falhou", "saldo_insuficiente")
    assert _ok(caio.get(f"{PED}/{p['id']}"))["status"] == "aguardando_pagamento"
    pend = {x["id"]: x["status"] for x in _cobrancas(caio, p)}
    assert pend[pix["id"]] == "pendente"  # recusa não derruba o Pix
    for _ in range(4):
        _cartao(caio, p, "recusa-" + uuid.uuid4().hex)
    _erro(
        caio.post(
            url,
            json={**sem_cartao, "card": {"token": "aprova-z9999", "payment_method_id": "visa"}},
        ),
        409,
        "muitas_tentativas",
    )

    # Em análise: fica pendente, bloqueia nova cobrança e o aviso do provedor resolve.
    q = _pedido(caio, produto, "1")
    analise = _cartao(caio, q, "analise-" + uuid.uuid4().hex, 2)
    assert analise["status"] == "pendente"
    _erro(
        caio.post(f"{PED}/{q['id']}/payments", json={"payer_email": "c@e.com"}),
        409,
        "pagamento_em_analise",
    )
    ref = _ref(sync_engine, analise["id"])
    fake.pay(ref, "50.00")
    assert _aviso(client, ref).status_code == 200
    pedido = _ok(caio.get(f"{PED}/{q['id']}"))
    assert (pedido["status"], pedido["payment_method"]) == ("confirmado", "cartao_credito")


def test_cartao_indisponivel_sem_chave_publica(
    cenario: Cenario, produto: str, fake: FakeProvider
) -> None:
    fake.public_key = None
    _conectar(cenario.ana)
    cfg = _ok(cenario.caio.get("/api/v1/payments/checkout-config"))
    assert (cfg["methods"], cfg["public_key"]) == (["pix"], None)
    p = _pedido(cenario.caio, produto)
    r = cenario.caio.post(
        f"{PED}/{p['id']}/payments",
        json={
            "method": "cartao_credito",
            "payer_email": "c@e.com",
            "card": {"token": "aprova-semchave", "payment_method_id": "visa"},
        },
    )
    _erro(r, 409, "cartao_indisponivel")
    assert fake.card_requests == []


def test_migracao_0015_desce_e_sobe(
    cenario: Cenario, produto: str, fake: FakeProvider, sync_engine: Engine
) -> None:
    from alembic import command

    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0014")  # sem cobrança com cartão: desce
    try:
        with sync_engine.connect() as conn:
            colunas = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name IN ('payments', 'payment_accounts')"
                )
            ).scalars()
            assert {"public_key", "installments", "card_brand", "failure_reason"}.isdisjoint(
                set(colunas)
            )
    finally:
        command.upgrade(cfg, "head")

    _conectar(cenario.ana)
    p = _pedido(cenario.caio, produto)
    _cartao(cenario.caio, p, "aprova-" + uuid.uuid4().hex)
    # Com cobrança no cartão, descer falha de propósito: cobrança não se apaga.
    with pytest.raises(Exception, match="ck_payments_method"):
        command.downgrade(cfg, "0014")
    command.upgrade(cfg, "head")
