"""Registro dos provedores de frete da plataforma (ADR-0032). Montado ao subir a API."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from sysordem_api.config import Settings
from sysordem_api.payments.crypto import TokenCipher
from sysordem_api.shipping.melhorenvio import MelhorEnvio
from sysordem_api.shipping.provider import ShippingProvider


@dataclass(frozen=True)
class ShippingRuntime:
    providers: dict[str, ShippingProvider]
    cipher: TokenCipher
    return_url: str

    def get(self, name: str) -> ShippingProvider | None:
        return self.providers.get(name)


def _melhorenvio(cfg: Settings) -> ShippingProvider | None:
    if not (cfg.me_client_id and cfg.me_client_secret and cfg.me_redirect_uri):
        return None
    return MelhorEnvio(
        client_id=cfg.me_client_id,
        client_secret=cfg.me_client_secret.get_secret_value(),
        redirect_uri=cfg.me_redirect_uri,
        api_url=cfg.me_api_url,
        user_agent=cfg.me_user_agent,
    )


def make_providers(cfg: Settings) -> list[ShippingProvider]:
    """Provedores configurados na plataforma. Os testes trocam esta função por falsos."""
    found = [_melhorenvio(cfg)]
    return [p for p in found if p is not None]


def build(cfg: Settings) -> ShippingRuntime | None:
    """Sem chave de cifra ou sem provedor configurado: frete indisponível."""
    if cfg.payments_key is None:
        return None
    providers = make_providers(cfg)
    if not providers:
        return None
    cipher = TokenCipher(cfg.payments_key.get_secret_value(), cfg.payments_key_id)
    return ShippingRuntime(
        providers={p.name: p for p in providers}, cipher=cipher, return_url=cfg.shipping_return_url
    )


def get_runtime(request: Request) -> ShippingRuntime | None:
    runtime: ShippingRuntime | None = getattr(request.app.state, "shipping", None)
    return runtime


ShippingDep = Annotated[ShippingRuntime | None, Depends(get_runtime)]
