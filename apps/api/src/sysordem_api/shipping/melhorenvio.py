"""Adaptador Melhor Envio (OAuth2 e cotação). ADR-0032.

Formatos conferidos na documentação oficial (docs.melhorenvio.com.br, 13/12/2026). Nada aqui foi
testado no sandbox ainda: o adaptador só é declarado pronto depois disso (ADR-0009). Erros do
provedor nunca carregam corpo de resposta nem tokens.
"""

from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlencode

import httpx2 as httpx

from sysordem_api.db import utcnow
from sysordem_api.shipping.provider import (
    Option,
    ProviderAuthError,
    ProviderError,
    ProviderRejected,
    QuoteRequest,
    Service,
    Tokens,
)

# Só o necessário na parte A (a documentação pede o mínimo). A parte B pede as de etiqueta.
SCOPES = ("shipping-calculate", "users-read")
PRODUCTION = "https://melhorenvio.com.br"


def _money(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def option_from(data: dict[str, Any]) -> Option | None:
    """Uma linha da cotação. Sem `price` (ou com `error`) é serviço que não atende o trecho.
    [verificar no sandbox] o formato exato da linha com erro."""
    sid = data.get("id")
    if sid is None:
        return None
    raw_company = data.get("company")
    company: dict[str, Any] = raw_company if isinstance(raw_company, dict) else {}
    price = _money(data.get("custom_price") or data.get("price"))
    error = data.get("error")
    rng = data.get("custom_delivery_range") or data.get("delivery_range") or {}
    available = price is not None and not error
    return Option(
        service_id=str(sid)[:20],
        service=str(data.get("name") or "")[:60],
        company=str(company["name"])[:60] if company.get("name") else None,
        price=price if available else None,
        days_min=_int(rng.get("min")) if available else None,
        days_max=_int(rng.get("max")) if available else None,
        error=None if available else (str(error)[:200] if error else "Não atende"),
    )


class MelhorEnvio:
    name: str = "melhorenvio"
    label: str = "Melhor Envio"
    connect_mode: Literal["oauth"] = "oauth"

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        api_url: str,
        user_agent: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._base = api_url.rstrip("/")
        self.live_mode = self._base == PRODUCTION
        self._ua = user_agent
        self._http = client or httpx.AsyncClient(base_url=self._base, timeout=15.0)

    async def aclose(self) -> None:
        await self._http.aclose()

    # ---------- OAuth ----------

    def authorization_url(self, state: str) -> str:
        query = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "state": state,
            "scope": " ".join(SCOPES),
        }
        return f"{self._base}/oauth/authorize?{urlencode(query)}"

    async def _token(self, body: dict[str, Any]) -> Tokens:
        body = {
            "client_id": int(self._client_id) if self._client_id.isdigit() else self._client_id,
            "client_secret": self._client_secret,
            "redirect_uri": self._redirect_uri,
            **body,
        }
        data = await self._call("POST", "/oauth/token", None, json=body, auth_error=True)
        if not isinstance(data, dict):
            raise ProviderError("resposta de token inesperada")
        try:
            access = str(data["access_token"])
            refresh = str(data["refresh_token"])
            expires_at = utcnow() + timedelta(seconds=int(data["expires_in"]))
        except (KeyError, TypeError, ValueError):
            raise ProviderError("resposta de token inesperada") from None
        me = await self._call("GET", "/api/v2/me", access)
        if not isinstance(me, dict) or not me.get("id"):
            raise ProviderError("conta sem id")
        name = " ".join(str(me.get(k) or "").strip() for k in ("firstname", "lastname")).strip()
        return Tokens(
            access_token=access,
            refresh_token=refresh,
            expires_at=expires_at,
            external_user_id=str(me["id"])[:40],
            account_label=name[:120] or None,
        )

    async def exchange_code(self, code: str) -> Tokens:
        return await self._token({"grant_type": "authorization_code", "code": code})

    async def refresh(self, refresh_token: str) -> Tokens:
        return await self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})

    # ---------- cotação ----------

    async def quote(self, access_token: str, req: QuoteRequest) -> list[Option]:
        share = req.declared_value / len(req.volumes)
        body = {
            "from": {"postal_code": req.from_zip},
            "to": {"postal_code": req.to_zip},
            "volumes": [
                {
                    "height": v.height_cm,
                    "width": v.width_cm,
                    "length": v.length_cm,
                    "weight": float(Decimal(v.weight_grams) / 1000),
                    "insurance_value": float(share.quantize(Decimal("0.01"))),
                }
                for v in req.volumes
            ],
            "options": {"receipt": False, "own_hand": False},
        }
        data = await self._call("POST", "/api/v2/me/shipment/calculate", access_token, json=body)
        rows = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
        found = [option_from(r) for r in rows if isinstance(r, dict)]
        return [o for o in found if o is not None]

    async def services(self, access_token: str) -> list[Service]:
        """Serviços das transportadoras (`GET /api/v2/me/shipment/services`). Só leitura.
        [verificar no sandbox] a lista com a conta conectada."""
        data = await self._call("GET", "/api/v2/me/shipment/services", access_token)
        rows = data if isinstance(data, list) else []
        found: list[Service] = []
        for r in rows:
            if not isinstance(r, dict) or r.get("id") is None:
                continue
            raw_company = r.get("company")
            company: dict[str, Any] = raw_company if isinstance(raw_company, dict) else {}
            found.append(
                Service(
                    service_id=str(r["id"])[:20],
                    service=str(r.get("name") or "")[:60],
                    company=str(company["name"])[:60] if company.get("name") else None,
                )
            )
        return found

    # ---------- HTTP ----------

    async def _call(
        self,
        method: str,
        path: str,
        access_token: str | None,
        *,
        json: dict[str, Any] | None = None,
        auth_error: bool = False,
    ) -> Any:
        headers = {"Accept": "application/json", "User-Agent": self._ua}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        try:
            r = await self._http.request(method, path, json=json, headers=headers)
        except httpx.HTTPError:
            raise ProviderError(f"{method} {path}: falha de rede") from None
        # Token recusado, ou código/refresh do OAuth inválido (400/401 invalid_grant).
        if r.status_code in (401, 403) or (auth_error and r.status_code == 400):
            raise ProviderAuthError(f"{method}: {r.status_code}")
        if r.status_code == 422:
            raise ProviderRejected(f"{method}: 422")
        if r.status_code >= 400:
            raise ProviderError(f"{method}: {r.status_code}")
        try:
            return r.json()
        except ValueError:
            raise ProviderError(f"{method}: resposta não é JSON") from None
