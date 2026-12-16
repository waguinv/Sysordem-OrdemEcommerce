"""Contrato de convites e recuperação de senha (FND-004, ADR-0028).

Os tokens chegam por e-mail num link do app web (`#token=...`, fora dos logs) e voltam no corpo
das requisições, nunca na URL da API.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from sysordem_api.tenants.permissions import Role

Token = Annotated[
    str, Field(min_length=20, max_length=100, description="Token recebido por e-mail.")
]
NewPassword = Annotated[
    str, Field(min_length=10, max_length=256, description="Nova senha: de 10 a 256 caracteres.")
]


class InviteCreate(BaseModel):
    email: EmailStr
    role: Role = Field(description="Papel que a pessoa terá. Só um dono convida outro dono.")


class InviteOut(BaseModel):
    id: UUID
    email: EmailStr
    role: Role
    invited_by: UUID | None
    created_at: datetime
    expires_at: datetime = Field(description="O convite vale 7 dias.")
    email_sent: bool = Field(
        description=(
            "Se o e-mail saiu agora. Falso quando o envio falhou ou o e-mail não está configurado: "
            "reenvie depois (POST de novo para o mesmo e-mail gera um link novo)."
        )
    )


class InviteLookupIn(BaseModel):
    token: Token


class InviteLookupOut(BaseModel):
    tenant_name: str
    email: EmailStr = Field(description="E-mail convidado: só ele aceita.")
    role: Role
    expires_at: datetime
    account_exists: bool = Field(
        description="Se já há conta com esse e-mail: então é preciso entrar antes de aceitar."
    )


class InviteAcceptIn(BaseModel):
    token: Token
    name: str | None = Field(
        default=None, min_length=1, max_length=120, description="Só para criar a conta."
    )
    password: NewPassword | None = Field(default=None, description="Só para criar a conta.")


class InviteAcceptOut(BaseModel):
    tenant_id: UUID
    role: Role
    account_created: bool = Field(
        description="Conta criada agora: a resposta já traz o cookie da sessão nova."
    )


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: Token
    new_password: NewPassword


class SignupIn(BaseModel):
    """Cadastro aberto (ADR-0043): cria só a conta; a empresa vem depois, em POST /tenants."""

    name: str = Field(min_length=1, max_length=120, description="Nome da pessoa.")
    email: EmailStr
    password: NewPassword
