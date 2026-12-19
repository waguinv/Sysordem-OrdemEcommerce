"""Formatos do plano da empresa para o painel (SUB-001, ADR-0040)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

BillingSituation = Literal["ACTIVE", "GRACE", "BLOCKED"]
TenantStatus = Literal["ACTIVE", "SUSPENDED"]
Feature = Literal["pagamentos_online", "frete_integrado", "automacoes", "pdv", "atacado"]
LimitKey = Literal["produtos", "usuarios", "pedidos_mes", "ia_fotos_mes"]

FEATURES: tuple[Feature, ...] = (
    "pagamentos_online",
    "frete_integrado",
    "automacoes",
    "pdv",
    "atacado",
)
LIMIT_KEYS: tuple[LimitKey, ...] = ("produtos", "usuarios", "pedidos_mes", "ia_fotos_mes")
TRIAL_DAYS = 14
DEFAULT_GRACE_DAYS = 7


class LimitOut(BaseModel):
    key: LimitKey
    used: int = Field(ge=0)
    max: int | None = Field(default=None, description="null = sem limite.")


class TenantPlanOut(BaseModel):
    plan_code: str
    plan_name: str
    trial: bool = Field(description="Empresa no teste grátis do cadastro aberto.")
    situation: BillingSituation = Field(
        description="ACTIVE: em dia. GRACE: venceu, na tolerância (mostrar aviso amarelo). "
        "BLOCKED: cadastros novos bloqueados (aviso vermelho); a loja virtual segue vendendo."
    )
    access_until: date | None = Field(default=None, description="null = sem prazo.")
    grace_until: date | None = None
    days_left: int | None = Field(
        default=None, description="Dias até o fim do prazo (ou do teste); null sem prazo."
    )
    limits: list[LimitOut]
    features: list[Feature] = Field(description="Recursos que o plano inclui.")
