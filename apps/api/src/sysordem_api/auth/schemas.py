"""Formatos de entrada e saída do login (contrato público da API)."""

from datetime import datetime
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
