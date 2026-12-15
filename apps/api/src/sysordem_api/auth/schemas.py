"""Formatos de entrada e saída do login (contrato público da API)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: UUID
    email: EmailStr
    name: str
    active_tenant_id: UUID | None = Field(
        default=None, description="Empresa ativa da sessão; null até escolher (ver /me/tenants)."
    )


class SessionOut(BaseModel):
    user: UserOut
    expires_at: datetime = Field(description="Fim da sessão por ociosidade (renova a cada uso).")


# ---------- Verificação em duas etapas (FND-003, ADR-0039) ----------

MFA_CODE_PATTERN = r"^(\d{6}|[A-Za-z0-9]{5}-?[A-Za-z0-9]{5})$"
MfaAction = Literal[
    "mfa.ativada", "mfa.desativada", "mfa.codigos_gerados", "mfa.codigo_recuperacao_usado"
]


class MfaChallengeOut(BaseModel):
    """Resposta 202 do login quando a pessoa tem a verificação ligada: falta o código."""

    mfa_required: Literal[True] = True
    challenge: str = Field(
        description="Identificador opaco do desafio. Vale 5 minutos e só uma vez."
    )
    expires_at: datetime


class MfaVerifyRequest(BaseModel):
    challenge: str = Field(min_length=20, max_length=128)
    code: str = Field(
        pattern=MFA_CODE_PATTERN,
        description="6 dígitos do aplicativo ou um código de recuperação (XXXXX-XXXXX).",
    )


class MfaCodeRequest(BaseModel):
    code: str = Field(
        pattern=MFA_CODE_PATTERN,
        description="6 dígitos do aplicativo autenticador ou um código de recuperação.",
    )


class MfaEventOut(BaseModel):
    action: MfaAction
    occurred_at: datetime
    this_session: bool = Field(description="O evento aconteceu nesta sessão.")


class MfaStatusOut(BaseModel):
    enabled: bool
    enabled_at: datetime | None = None
    required: bool = Field(
        description="A pessoa é dona ou administradora em alguma empresa: precisa ligar antes das "
        "ações sensíveis (pagamentos, equipe, anonimizar cliente)."
    )
    available: bool = Field(
        description="False quando o servidor não tem a chave de cifra (409 ao ativar)."
    )
    session_verified: bool = Field(description="Esta sessão passou pela segunda etapa.")
    recovery_codes_left: int = Field(ge=0, le=10)
    recent_events: list[MfaEventOut] = Field(
        description="Últimos 10 eventos, do mais novo ao mais antigo."
    )


class MfaSetupOut(BaseModel):
    secret: str = Field(
        description="Segredo em base32, para digitar no aplicativo. Mostrado só agora."
    )
    otpauth_uri: str = Field(description="Endereço otpauth:// para gerar o QR Code no navegador.")
    issuer: str
    account: str


class RecoveryCodesOut(BaseModel):
    codes: list[str] = Field(
        min_length=10, max_length=10, description="Mostrados uma única vez. Cada um vale uma vez."
    )
