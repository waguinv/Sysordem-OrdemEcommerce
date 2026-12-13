"""Pagamentos sem banco: cifra, assinatura do webhook, tradução das respostas do Mercado Pago,
adaptador com HTTP simulado e registro de provedores (ADR-0023)."""

import asyncio
import base64
import functools
import hashlib
import hmac
import json
import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2 as httpx
import pytest

from sysordem_api.config import Settings
from sysordem_api.payments import registry, service
from sysordem_api.payments.crypto import CipherError, TokenCipher
from sysordem_api.payments.mercadopago import MercadoPago, charge_from_order, verify_signature
from sysordem_api.payments.provider import (
    CardRequest,
    PixRequest,
    ProviderAuthError,
    ProviderError,
)

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
NOW = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
SECRET = "segredo-do-webhook"


def sync(f: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., None]:
    """Roda o teste assíncrono sem plugin (o projeto não usa pytest-asyncio)."""

    @functools.wraps(f)
    def run(*args: Any, **kwargs: Any) -> None:
        asyncio.run(f(*args, **kwargs))

    return run


# ---------- cifra ----------


def test_cifra_ida_e_volta_e_amarrada_a_empresa_e_campo() -> None:
    c = TokenCipher(KEY, "k1")
    a, b = uuid.uuid4(), uuid.uuid4()
    blob = c.encrypt(a, "access", "APP_USR-token")
    assert b"APP_USR" not in blob
    assert c.decrypt(a, "access", blob) == "APP_USR-token"
    assert c.encrypt(a, "access", "x") != c.encrypt(a, "access", "x")  # nonce novo a cada vez
    with pytest.raises(CipherError):
        c.decrypt(b, "access", blob)  # copiado para outra empresa
    with pytest.raises(CipherError):
        c.decrypt(a, "refresh", blob)  # trocado de campo
    with pytest.raises(CipherError):
        TokenCipher(base64.urlsafe_b64encode(b"x" * 32).decode(), "k2").decrypt(a, "access", blob)


def test_chave_precisa_ter_32_bytes() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        TokenCipher(base64.urlsafe_b64encode(b"curta").decode(), "k1")
    with pytest.raises(ValueError):
        TokenCipher("não é base64!", "k1")


# ---------- assinatura ----------


def _sign(data_id: str, request_id: str, ts: int, secret: str = SECRET) -> str:
    manifest = f"id:{data_id.lower()};request-id:{request_id};ts:{ts};"
    v1 = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return f"ts={ts},v1={v1}"


def test_assinatura_valida_em_segundos_e_milissegundos() -> None:
    ts = int(NOW.timestamp())
    assert verify_signature(SECRET, _sign("ORD01ABC", "req-1", ts), "req-1", "ORD01ABC", NOW)
    ms = ts * 1000
    assert verify_signature(SECRET, _sign("ORD01ABC", "req-1", ms), "req-1", "ORD01ABC", NOW)


@pytest.mark.parametrize(
    "mexer",
    [
        {"secret": "outro"},
        {"data_id": "ORD01XYZ"},
        {"request_id": "req-2"},
        {"ts_delta": -301},
        {"ts_delta": 301},
    ],
)
def test_assinatura_recusada(mexer: dict[str, Any]) -> None:
    ts = int(NOW.timestamp())
    header = _sign("ORD01ABC", "req-1", ts + mexer.get("ts_delta", 0), mexer.get("secret", SECRET))
    assert not verify_signature(
        SECRET,
        header,
        mexer.get("request_id", "req-1"),
        mexer.get("data_id", "ORD01ABC"),
        NOW,
    )


def test_assinatura_incompleta_e_recusada() -> None:
    assert not verify_signature(SECRET, "", "req-1", "ORD01ABC", NOW)
    assert not verify_signature(SECRET, "ts=abc,v1=00", "req-1", "ORD01ABC", NOW)
    ts = int(NOW.timestamp())
    assert not verify_signature(SECRET, _sign("ORD01ABC", "req-1", ts), "", "ORD01ABC", NOW)
    assert not verify_signature(SECRET, _sign("", "req-1", ts), "req-1", "", NOW)


# ---------- tradução da order ----------


def _order(status: str, detail: str = "", **extra: Any) -> dict[str, Any]:
    pay: dict[str, Any] = {"amount": "50.00", "payment_method": {"id": "pix"}}
    pay.update(extra.pop("payment", {}))
    return {
        "id": "ORD01X",
        "status": status,
        "status_detail": detail,
        "transactions": {"payments": [pay]},
        **extra,
    }


@pytest.mark.parametrize(
    ("status", "detail", "esperado"),
    [
        ("action_required", "waiting_transfer", "pendente"),
        ("created", "", "pendente"),
        ("processing", "", "pendente"),
        ("algo_novo", "", "pendente"),  # desconhecido nunca confirma
        ("processed", "accredited", "aprovado"),
        ("processed", "partially_refunded", "aprovado"),
        ("processed", "refunded", "estornado"),
        ("refunded", "refunded", "estornado"),
        ("canceled", "canceled_by_api", "cancelado"),
        ("expired", "", "expirado"),
        ("failed", "rejected", "falhou"),
    ],
)
def test_traduz_situacao(status: str, detail: str, esperado: str) -> None:
    assert charge_from_order(_order(status, detail)).status == esperado


def test_traduz_pix_e_valor_pago() -> None:
    pend = charge_from_order(
        _order(
            "action_required",
            payment={
                "payment_method": {"qr_code": "000201", "qr_code_base64": "", "ticket_url": "u"}
            },
        )
    )
    assert (pend.ref, pend.qr_code, pend.qr_code_base64, pend.ticket_url) == (
        "ORD01X",
        "000201",
        None,
        "u",
    )
    pago = charge_from_order(_order("processed", "accredited", total_paid_amount="50.00"))
    assert pago.paid_amount == Decimal("50.00")
    sem_total = charge_from_order(
        _order("processed", "accredited", payment={"paid_amount": "49.9"})
    )
    assert sem_total.paid_amount == Decimal("49.9")


# ---------- adaptador com HTTP simulado ----------


def _mp(handler: Any) -> MercadoPago:
    client = httpx.AsyncClient(
        base_url="https://api.mercadopago.com", transport=httpx.MockTransport(handler)
    )
    return MercadoPago(
        client_id="123",
        client_secret="cs",
        webhook_secret=SECRET,
        redirect_uri="https://api.exemplo.com/api/v1/payments/mercadopago/callback",
        api_url="https://api.mercadopago.com",
        auth_url="https://auth.mercadopago.com/authorization",
        client=client,
    )


def test_endereco_de_autorizacao_com_pkce() -> None:
    url = _mp(lambda r: httpx.Response(500)).authorization_url("estado", "desafio")
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://auth.mercadopago.com/authorization?")
    assert {k: v[0] for k, v in q.items()} == {
        "client_id": "123",
        "response_type": "code",
        "platform_id": "mp",
        "state": "estado",
        "redirect_uri": "https://api.exemplo.com/api/v1/payments/mercadopago/callback",
        "code_challenge": "desafio",
        "code_challenge_method": "S256",
    }


@sync
async def test_cria_pix_com_idempotencia_e_token() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(
            201,
            json=_order(
                "action_required",
                payment={"payment_method": {"qr_code": "0002", "ticket_url": "t"}},
            ),
        )

    mp = _mp(handler)
    req = PixRequest("chave-1", "pedido-7", Decimal("50"), "a@b.com", 30)
    charge = await mp.create_pix("TOKEN", req)
    assert (charge.ref, charge.status, charge.qr_code) == ("ORD01X", "pendente", "0002")
    r = seen[0]
    assert (r.method, r.url.path) == ("POST", "/v1/orders")
    assert r.headers["Authorization"] == "Bearer TOKEN"
    assert r.headers["X-Idempotency-Key"] == "chave-1"
    body = json.loads(r.content)
    assert body["total_amount"] == "50.00"
    assert body["external_reference"] == "pedido-7"
    pay = body["transactions"]["payments"][0]
    assert pay == {
        "amount": "50.00",
        "payment_method": {"id": "pix", "type": "bank_transfer"},
        "expiration_time": "PT30M",
    }


@pytest.mark.parametrize(("status", "erro"), [(401, ProviderAuthError), (500, ProviderError)])
@sync
async def test_erros_do_provedor(status: int, erro: type[Exception]) -> None:
    mp = _mp(lambda r: httpx.Response(status, json={"message": "dado sensível"}))
    with pytest.raises(erro) as exc:
        await mp.get_charge("TOKEN", "ORD01X")
    assert "sensível" not in str(exc.value)  # nunca carrega o corpo da resposta


@sync
async def test_falha_de_rede_e_pix_sem_qr() -> None:
    def cai(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sem rede")

    with pytest.raises(ProviderError):
        await _mp(cai).get_charge("TOKEN", "ORD01X")
    sem_qr = _mp(lambda r: httpx.Response(201, json=_order("action_required")))
    with pytest.raises(ProviderError):
        await sem_qr.create_pix("T", PixRequest("k", "p", Decimal("1"), "a@b.com", 5))


@sync
async def test_troca_codigo_por_tokens_e_le_apelido() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path == "/oauth/token":
            body = json.loads(r.content)
            assert body["grant_type"] == "authorization_code"
            assert (body["code"], body["code_verifier"], body["client_secret"]) == (
                "codigo",
                "verificador",
                "cs",
            )
            return httpx.Response(
                200,
                json={
                    "access_token": "APP_USR-a",
                    "refresh_token": "TG-r",
                    "expires_in": 15552000,
                    "user_id": 987,
                    "live_mode": False,
                },
            )
        assert r.headers["Authorization"] == "Bearer APP_USR-a"
        return httpx.Response(200, json={"nickname": "LOJA_TESTE"})

    tokens = await _mp(handler).exchange_code("codigo", "verificador")
    assert (tokens.access_token, tokens.refresh_token, tokens.external_user_id) == (
        "APP_USR-a",
        "TG-r",
        "987",
    )
    assert (tokens.live_mode, tokens.account_label) == (False, "LOJA_TESTE")
    assert tokens.expires_at > datetime.now(UTC) + timedelta(days=170)


@sync
async def test_codigo_recusado_vira_erro_de_autorizacao() -> None:
    mp = _mp(lambda r: httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(ProviderAuthError):
        await mp.refresh("TG-velho")


@sync
async def test_devolucao_usa_chave_de_idempotencia() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        assert (r.url.path, r.headers["X-Idempotency-Key"]) == ("/v1/orders/ORD01X/refund", "e-1")
        return httpx.Response(200, json=_order("refunded", "refunded"))

    assert (await _mp(handler).refund("T", "ORD01X", "e-1")).status == "estornado"


# ---------- registro de provedores ----------


def _cfg(**kw: Any) -> Settings:
    base: dict[str, Any] = {
        "env": "test",
        "database_url": "postgresql://x",
        "redis_url": "redis://x",
    }
    base["cookie_secure"] = False
    base["cookie_name"] = "c"
    return Settings(**(base | kw))


MP_CFG = {
    "mp_client_id": "1",
    "mp_client_secret": "s",
    "mp_webhook_secret": "w",
    "mp_redirect_uri": "https://api/cb",
}


def test_registro_so_liga_com_chave_e_provedor_configurado() -> None:
    assert registry.build(_cfg(**MP_CFG)) is None  # sem chave de cifra
    assert registry.build(_cfg(payments_key=KEY)) is None  # sem provedor
    assert registry.build(_cfg(payments_key=KEY, **(MP_CFG | {"mp_redirect_uri": None}))) is None
    rt = registry.build(_cfg(payments_key=KEY, **MP_CFG))
    assert rt is not None
    assert list(rt.providers) == ["mercadopago"]
    assert rt.get("asaas") is None
    assert [(p.name, p.label, p.methods, p.connect_mode) for p in service.list_providers(rt)] == [
        ("mercadopago", "Mercado Pago", ["pix", "cartao_credito"], "oauth")
    ]
    assert service.list_providers(None) == []


# ---------- cartão (PAY-002) ----------


@pytest.mark.parametrize(
    ("detalhe", "motivo"),
    [
        ("insufficient_amount", "saldo_insuficiente"),
        ("bad_filled_card_data", "dados_incorretos"),
        ("required_call_for_authorize", "autorizar_com_banco"),
        ("high_risk", "recusado_por_seguranca"),
        ("cc_rejected_card_disabled", "cartao_bloqueado"),
        ("processing_error", "recusado"),
        ("algo_novo", "recusado"),
    ],
)
def test_motivo_da_recusa(detalhe: str, motivo: str) -> None:
    pelo_pagamento = charge_from_order(
        _order("failed", "failed", payment={"status_detail": detalhe})
    )
    assert (pelo_pagamento.status, pelo_pagamento.failure_reason) == ("falhou", motivo)
    pela_order = charge_from_order(_order("failed", detalhe))
    assert pela_order.failure_reason == motivo
    assert charge_from_order(_order("processed", "accredited")).failure_reason is None


def _card_req(cpf: str | None = "12345678909") -> CardRequest:
    return CardRequest("chave-c", "pedido-9", Decimal("80"), "a@b.com", cpf, "tok123", "master", 4)


@sync
async def test_cria_cobranca_no_cartao() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(201, json=_order("processed", "accredited", total_paid_amount="80"))

    charge = await _mp(handler).create_card("TOKEN", _card_req())
    assert (charge.status, charge.paid_amount) == ("aprovado", Decimal("80"))
    r = seen[0]
    assert r.headers["X-Idempotency-Key"] == "chave-c"
    body = json.loads(r.content)
    assert body["payer"] == {
        "email": "a@b.com",
        "identification": {"type": "CPF", "number": "12345678909"},
    }
    assert body["transactions"]["payments"][0] == {
        "amount": "80.00",
        "payment_method": {
            "id": "master",
            "type": "credit_card",
            "token": "tok123",
            "installments": 4,
        },
    }
    sem_cpf = await _mp(handler).create_card("TOKEN", _card_req(None))
    assert sem_cpf.status == "aprovado"
    assert "identification" not in json.loads(seen[1].content)["payer"]


@sync
async def test_recusa_vem_como_402_com_a_order() -> None:
    recusa = _order("failed", "failed", payment={"status_detail": "insufficient_amount"})
    charge = await _mp(lambda r: httpx.Response(402, json=recusa)).create_card("T", _card_req())
    assert (charge.ref, charge.status, charge.failure_reason) == (
        "ORD01X",
        "falhou",
        "saldo_insuficiente",
    )
    # 402 com order "aprovada" nunca confirma pedido: erro do provedor.
    estranha = _order("processed", "accredited", total_paid_amount="80")
    with pytest.raises(ProviderError):
        await _mp(lambda r: httpx.Response(402, json=estranha)).create_card("T", _card_req())
    # 402 sem order recusada, ou 402 em outra chamada: erro do provedor.
    with pytest.raises(ProviderError):
        await _mp(lambda r: httpx.Response(402, json={"message": "x"})).create_card(
            "T", _card_req()
        )
    with pytest.raises(ProviderError):
        await _mp(lambda r: httpx.Response(402, json=recusa)).get_charge("T", "ORD01X")


@sync
async def test_chave_publica_vem_do_oauth() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path == "/oauth/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "APP_USR-a",
                    "refresh_token": "TG-r",
                    "expires_in": 100,
                    "user_id": 1,
                    "public_key": "APP_USR-pub",
                },
            )
        return httpx.Response(200, json={})

    assert (await _mp(handler).exchange_code("c", "v")).public_key == "APP_USR-pub"
