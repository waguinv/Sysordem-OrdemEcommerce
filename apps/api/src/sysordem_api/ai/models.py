"""Registro de custo da IA (AI-001, ADR-0041 §5 e §6).

`ai_usage` é da empresa (RLS): uma linha por chamada à IA, com tokens e custo. Não guarda a
foto, o texto da resposta nem dado pessoal. `ai_platform_months` é da plataforma (sem empresa,
sem RLS, como `plans`): a soma do custo do mês de todas as empresas, para o teto.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


class AiUsage(Base):
    __tablename__ = "ai_usage"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cache_read_tokens: Mapped[int] = mapped_column(Integer)
    cache_write_tokens: Mapped[int] = mapped_column(Integer)
    cost_micro_usd: Mapped[int] = mapped_column(BigInteger)
    # ok: rascunho entregue (conta no limite do plano). sem_resultado: a IA respondeu sem
    # rascunho (foto sem produto, recusa, resposta cortada); custa para a plataforma, mas não
    # conta no limite da empresa.
    outcome: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AiPlatformMonth(Base):
    __tablename__ = "ai_platform_months"

    month: Mapped[date] = mapped_column(Date, primary_key=True)
    cost_micro_usd: Mapped[int] = mapped_column(BigInteger)
    calls: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
