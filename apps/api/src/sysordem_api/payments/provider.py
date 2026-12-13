"""Interface única de provedor de pagamento (ADR-0009, ADR-0023 §7).

O serviço só conversa com esta interface; o Mercado Pago é o primeiro adaptador e os testes
usam um adaptador falso com os mesmos formatos.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol

# Situação da cobrança no provedor, já traduzida para os estados da cobrança.
ChargeStatus = Literal["pendente", "aprovado", "cancelado", "expirado", "estornado", "falhou"]
# Motivo resumido de cartão recusado (ADR-0029); o detalhe do provedor não sai daqui.
FailureReason = Literal[
    "saldo_insuficiente",
    "dados_incorretos",
    "autorizar_com_banco",
    "cartao_bloqueado",
    "recusado_por_seguranca",
    "pagamento_duplicado",
    "muitas_tentativas",
    "recusado",
]


class ProviderError(Exception):
    """Provedor indisponível ou resposta inesperada: tente de novo depois."""


class ProviderAuthError(ProviderError):
    """Token recusado (autorização vencida ou revogada): a loja precisa conectar de novo."""


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: datetime
    external_user_id: str
    live_mode: bool
    account_label: str | None
    public_key: str | None = None


@dataclass(frozen=True)
class PixRequest:
    idempotency_key: str
    external_reference: str
    amount: Decimal
    payer_email: str
    expires_in_minutes: int


@dataclass(frozen=True)
class CardRequest:
    idempotency_key: str
    external_reference: str
    amount: Decimal
    payer_email: str
    payer_cpf: str | None
    token: str  # uso único, gerado no navegador; nunca gravado nem logado
    brand: str
    installments: int


@dataclass(frozen=True)
class Charge:
    ref: str
    status: ChargeStatus
    paid_amount: Decimal | None = None
    qr_code: str | None = None
    qr_code_base64: str | None = None
    ticket_url: str | None = None
    failure_reason: FailureReason | None = None


class PaymentProvider(Protocol):
    name: str  # identificador gravado no banco e usado nas rotas (`/webhooks/{name}`)
    label: str  # nome para mostrar à loja
    methods: tuple[str, ...]  # formas de pagamento já suportadas pelo adaptador
    connect_mode: Literal["oauth"]

    def authorization_url(self, state: str, code_challenge: str) -> str: ...

    async def exchange_code(self, code: str, code_verifier: str) -> Tokens: ...

    async def refresh(self, refresh_token: str) -> Tokens: ...

    async def create_pix(self, access_token: str, req: PixRequest) -> Charge: ...

    async def create_card(self, access_token: str, req: CardRequest) -> Charge: ...

    async def get_charge(self, access_token: str, ref: str) -> Charge: ...

    async def refund(self, access_token: str, ref: str, idempotency_key: str) -> Charge: ...

    def verify_webhook(
        self, x_signature: str, x_request_id: str, data_id: str, now: datetime
    ) -> bool: ...

    async def aclose(self) -> None: ...
