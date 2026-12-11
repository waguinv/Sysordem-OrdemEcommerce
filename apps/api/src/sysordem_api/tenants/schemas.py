"""Formatos de entrada e saída de empresas (contrato público)."""

import re
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
# Endereços que o app web usa ou pode vir a usar (loja em /{slug}).
RESERVED_SLUGS = frozenset(
    {
        "api",
        "app",
        "admin",
        "www",
        "static",
        "assets",
        "login",
        "entrar",
        "sair",
        "conta",
        "suporte",
        "ajuda",
        "health",
        "docs",
        "loja",
        "lojas",
        "painel",
        "sysordem",
    }
)


class TenantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(
        min_length=3,
        max_length=40,
        description="Endereço da loja: minúsculas, números e hífen; ex.: atelie-da-ana.",
    )

    @field_validator("slug")
    @classmethod
    def _slug_valido(cls, v: str) -> str:
        if not SLUG_RE.match(v) or "--" in v:
            raise ValueError("use minúsculas, números e hífen, sem começar ou terminar com hífen")
        if v in RESERVED_SLUGS:
            raise ValueError("endereço reservado")
        return v


class ActiveTenantRequest(BaseModel):
    tenant_id: UUID


class TenantOut(BaseModel):
    id: UUID
    name: str
    slug: str
    role: str = Field(description="Papel do usuário nesta empresa: dono, administrador ou equipe.")
