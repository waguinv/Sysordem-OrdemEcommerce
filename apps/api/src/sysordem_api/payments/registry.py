"""Registro dos provedores de pagamento que a plataforma oferece (ADR-0023 §0).

Montado uma vez ao subir a API. Para um provedor novo: escrever o adaptador (interface em
`provider.py`), acrescentá-lo em `make_providers` e liberar o nome nas regras do banco.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from sysordem_api.config import Settings
from sysordem_api.payments.crypto import TokenCipher
from sysordem_api.payments.mercadopago import MercadoPago
from sysordem_api.payments.provider import PaymentProvider


@dataclass(frozen=True)
class PaymentsRuntime:
    providers: dict[str, PaymentProvider]
    cipher: TokenCipher
    return_url: str

    def get(self, name: str) -> PaymentProvider | None:
        return self.providers.get(name)


def _mercadopago(cfg: Settings) -> PaymentProvider | None:
    if not (cfg.mp_client_id and cfg.mp_client_secret and cfg.mp_webhook_secret):
        return None
    if not cfg.mp_redirect_uri:
        return None
    return MercadoPago(
        client_id=cfg.mp_client_id,
        client_secret=cfg.mp_client_secret.get_secret_value(),
        webhook_secret=cfg.mp_webhook_secret.get_secret_value(),
        redirect_uri=cfg.mp_redirect_uri,
        api_url=cfg.mp_api_url,
        auth_url=cfg.mp_auth_url,
    )


def make_providers(cfg: Settings) -> list[PaymentProvider]:
    """Provedores configurados na plataforma. Os testes trocam esta função por falsos."""
    found = [_mercadopago(cfg)]
    return [p for p in found if p is not None]


def build(cfg: Settings) -> PaymentsRuntime | None:
    """Sem chave de cifra ou sem nenhum provedor configurado: pagamentos indisponíveis."""
    if cfg.payments_key is None:
        return None
    providers = make_providers(cfg)
    if not providers:
        return None
    cipher = TokenCipher(cfg.payments_key.get_secret_value(), cfg.payments_key_id)
    return PaymentsRuntime(
        providers={p.name: p for p in providers}, cipher=cipher, return_url=cfg.payments_return_url
    )


def get_runtime(request: Request) -> PaymentsRuntime | None:
    runtime: PaymentsRuntime | None = getattr(request.app.state, "payments", None)
    return runtime


RuntimeDep = Annotated[PaymentsRuntime | None, Depends(get_runtime)]
