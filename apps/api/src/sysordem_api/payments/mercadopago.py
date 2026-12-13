"""Adaptador Mercado Pago (API de Orders, OAuth com PKCE). ADR-0023.

Formatos conferidos na documentação oficial (Mercado Pago Developers, 12/12/2026). Nada aqui
foi testado no sandbox ainda: o adaptador só é declarado pronto depois disso (ADR-0009).
Erros do provedor nunca carregam corpo de resposta nem tokens (podem ter dado pessoal).
"""

import hashlib
import hmac
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx2 as httpx

from sysordem_api.db import utcnow
from sysordem_api.payments.provider import (
    CardRequest,
    Charge,
    ChargeStatus,
    FailureReason,
    PixRequest,
    ProviderAuthError,
    ProviderError,
    Tokens,
)

WEBHOOK_TOLERANCE = timedelta(minutes=5)


def _ts(value: str) -> datetime | None:
    try:
        n = int(value)
    except ValueError:
        return None
    if n > 10**11:  # a documentação fala em milissegundos em alguns pontos
        n //= 1000
    return datetime.fromtimestamp(n, tz=utcnow().tzinfo)


def verify_signature(
    secret: str, x_signature: str, x_request_id: str, data_id: str, now: datetime
) -> bool:
    """`x-signature` = "ts=<ts>,v1=<hmac>"; manifesto `id:<data.id>;request-id:<id>;ts:<ts>;`.

    O `data.id` entra em minúsculas (documentação do Mercado Pago). Recusa aviso com `ts`
    fora de 5 minutos (repetição antiga)."""
    parts = dict(p.strip().split("=", 1) for p in x_signature.split(",") if "=" in p)
    ts, v1 = parts.get("ts"), parts.get("v1")
    if not ts or not v1 or not data_id or not x_request_id:
        return False
    when = _ts(ts)
    if when is None or abs(now - when) > WEBHOOK_TOLERANCE:
        return False
    manifest = f"id:{data_id.lower()};request-id:{x_request_id};ts:{ts};"
    expected = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, v1)


def _money(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


# `status_detail` de cartão recusado → motivo resumido (ADR-0029). Primeiro os da API de Orders
# (tabela "Status da order", 13/12/2026), depois os antigos da API de Payments, por garantia.
# Desconhecido vira `recusado`. [verificar no sandbox]
_REASONS: dict[str, FailureReason] = {
    "insufficient_amount": "saldo_insuficiente",
    "amount_limit_exceeded": "saldo_insuficiente",
    "bad_filled_card_data": "dados_incorretos",
    "invalid_card_token": "dados_incorretos",
    "invalid_installments": "dados_incorretos",
    "required_call_for_authorize": "autorizar_com_banco",
    "rejected_by_issuer": "autorizar_com_banco",
    "card_disabled": "cartao_bloqueado",
    "high_risk": "recusado_por_seguranca",
    "max_attempts_exceeded": "muitas_tentativas",
    "cc_rejected_insufficient_amount": "saldo_insuficiente",
    "cc_rejected_bad_filled_card_number": "dados_incorretos",
    "cc_rejected_bad_filled_date": "dados_incorretos",
    "cc_rejected_bad_filled_security_code": "dados_incorretos",
    "cc_rejected_bad_filled_other": "dados_incorretos",
    "cc_rejected_call_for_authorize": "autorizar_com_banco",
    "cc_rejected_card_disabled": "cartao_bloqueado",
    "cc_rejected_high_risk": "recusado_por_seguranca",
    "cc_rejected_blacklist": "recusado_por_seguranca",
    "cc_rejected_3ds_challenge": "recusado_por_seguranca",
    "cc_rejected_3ds_mandatory": "recusado_por_seguranca",
    "cc_rejected_duplicated_payment": "pagamento_duplicado",
    "cc_rejected_max_attempts": "muitas_tentativas",
}


def failure_reason(*details: Any) -> FailureReason:
    for d in details:
        if isinstance(d, str) and d in _REASONS:
            return _REASONS[d]
    return "recusado"


def charge_from_order(data: dict[str, Any]) -> Charge:
    """Traduz uma order do Mercado Pago. Situação desconhecida conta como pendente: nunca
    confirma pedido por engano."""
    status, detail = data.get("status"), data.get("status_detail")
    mapped: ChargeStatus
    if status == "refunded" or (status == "processed" and detail == "refunded"):
        mapped = "estornado"
    elif status == "processed":
        mapped = "aprovado"
    elif status in ("canceled", "cancelled"):
        mapped = "cancelado"
    elif status == "expired":
        mapped = "expirado"
    elif status == "failed":
        mapped = "falhou"
    else:  # created, action_required, processing...
        mapped = "pendente"
    payments = (data.get("transactions") or {}).get("payments") or []
    first = payments[0] if payments else {}
    method = first.get("payment_method") or {}
    reason = failure_reason(first.get("status_detail"), detail) if mapped == "falhou" else None
    paid = _money(data.get("total_paid_amount"))
    if paid is None and mapped == "aprovado":
        paid = sum((_money(p.get("paid_amount")) or Decimal(0) for p in payments), Decimal(0))
    return Charge(
        ref=str(data.get("id") or ""),
        status=mapped,
        paid_amount=paid,
        qr_code=method.get("qr_code"),
        qr_code_base64=method.get("qr_code_base64") or None,
        ticket_url=method.get("ticket_url"),
        failure_reason=reason,
    )


class MercadoPago:
    name: str = "mercadopago"
    label: str = "Mercado Pago"
    methods: tuple[str, ...] = ("pix", "cartao_credito")
    connect_mode: Literal["oauth"] = "oauth"

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        webhook_secret: str,
        redirect_uri: str,
        api_url: str,
        auth_url: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._webhook_secret = webhook_secret
        self._redirect_uri = redirect_uri
        self._auth_url = auth_url
        self._http = client or httpx.AsyncClient(base_url=api_url, timeout=10.0)

    async def aclose(self) -> None:
        await self._http.aclose()

    # ---------- OAuth ----------

    def authorization_url(self, state: str, code_challenge: str) -> str:
        query = {
            "client_id": self._client_id,
            "response_type": "code",
            "platform_id": "mp",
            "state": state,
            "redirect_uri": self._redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{self._auth_url}?{urlencode(query)}"

    async def _token(self, body: dict[str, str]) -> Tokens:
        body = {"client_id": self._client_id, "client_secret": self._client_secret, **body}
        data = await self._call("POST", "/oauth/token", None, json=body, auth_error=True)
        try:
            access = str(data["access_token"])
            tokens = Tokens(
                access_token=access,
                refresh_token=str(data["refresh_token"]),
                expires_at=utcnow() + timedelta(seconds=int(data["expires_in"])),
                external_user_id=str(data["user_id"]),
                live_mode=bool(data.get("live_mode", False)),
                account_label=None,
                public_key=str(data["public_key"])[:100] if data.get("public_key") else None,
            )
        except (KeyError, TypeError, ValueError):
            raise ProviderError("resposta de token inesperada") from None
        label = await self._label(access)
        return Tokens(**{**tokens.__dict__, "account_label": label})

    async def _label(self, access_token: str) -> str | None:
        try:
            me = await self._call("GET", "/users/me", access_token)
        except ProviderError:
            return None  # só para conferência na tela; não impede conectar
        nick = me.get("nickname")
        return str(nick)[:120] if nick else None

    async def exchange_code(self, code: str, code_verifier: str) -> Tokens:
        return await self._token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self._redirect_uri,
                "code_verifier": code_verifier,
            }
        )

    async def refresh(self, refresh_token: str) -> Tokens:
        return await self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})

    # ---------- cobranças ----------

    async def create_pix(self, access_token: str, req: PixRequest) -> Charge:
        amount = f"{req.amount:.2f}"
        body = {
            "type": "online",
            "processing_mode": "automatic",
            "external_reference": req.external_reference,
            "total_amount": amount,
            "payer": {"email": req.payer_email},
            "transactions": {
                "payments": [
                    {
                        "amount": amount,
                        "payment_method": {"id": "pix", "type": "bank_transfer"},
                        "expiration_time": f"PT{req.expires_in_minutes}M",
                    }
                ]
            },
        }
        data = await self._call(
            "POST", "/v1/orders", access_token, json=body, idempotency_key=req.idempotency_key
        )
        charge = charge_from_order(data)
        if not charge.ref or not charge.qr_code:
            raise ProviderError("order sem id ou sem Pix")
        return charge

    async def create_card(self, access_token: str, req: CardRequest) -> Charge:
        amount = f"{req.amount:.2f}"
        payer: dict[str, Any] = {"email": req.payer_email}
        if req.payer_cpf:
            payer["identification"] = {"type": "CPF", "number": req.payer_cpf}
        body = {
            "type": "online",
            "processing_mode": "automatic",
            "external_reference": req.external_reference,
            "total_amount": amount,
            "payer": payer,
            "transactions": {
                "payments": [
                    {
                        "amount": amount,
                        "payment_method": {
                            "id": req.brand,
                            "type": "credit_card",
                            "token": req.token,
                            "installments": req.installments,
                        },
                    }
                ]
            },
        }
        # Recusa vem como 402 com a order (status `failed`) no corpo.
        data = await self._call(
            "POST",
            "/v1/orders",
            access_token,
            json=body,
            idempotency_key=req.idempotency_key,
            order_on_402=True,
        )
        charge = charge_from_order(data)
        if not charge.ref:
            raise ProviderError("order sem id")
        return charge

    async def get_charge(self, access_token: str, ref: str) -> Charge:
        return charge_from_order(await self._call("GET", f"/v1/orders/{ref}", access_token))

    async def refund(self, access_token: str, ref: str, idempotency_key: str) -> Charge:
        data = await self._call(
            "POST", f"/v1/orders/{ref}/refund", access_token, idempotency_key=idempotency_key
        )
        return charge_from_order(data)

    def verify_webhook(
        self, x_signature: str, x_request_id: str, data_id: str, now: datetime
    ) -> bool:
        return verify_signature(self._webhook_secret, x_signature, x_request_id, data_id, now)

    # ---------- HTTP ----------

    async def _call(
        self,
        method: str,
        path: str,
        access_token: str | None,
        *,
        json: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        auth_error: bool = False,
        order_on_402: bool = False,
    ) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        if idempotency_key:
            headers["X-Idempotency-Key"] = idempotency_key
        try:
            r = await self._http.request(method, path, json=json, headers=headers)
        except httpx.HTTPError:
            raise ProviderError(f"{method} {path.split('/')[1]}: falha de rede") from None
        # Token da loja recusado, ou código/refresh do OAuth inválido (400 invalid_grant).
        if r.status_code in (401, 403) or (auth_error and r.status_code == 400):
            raise ProviderAuthError(f"{method}: {r.status_code}")
        if r.status_code >= 400 and not (order_on_402 and r.status_code == 402):
            raise ProviderError(f"{method}: {r.status_code}")
        try:
            data = r.json()
        except ValueError:
            raise ProviderError(f"{method}: resposta não é JSON") from None
        if not isinstance(data, dict):
            raise ProviderError(f"{method}: resposta inesperada")
        if r.status_code == 402 and data.get("status") != "failed":
            raise ProviderError(f"{method}: 402 sem order recusada")
        return data
