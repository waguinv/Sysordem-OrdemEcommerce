"""cadastro de produto por foto com IA (AI-001, ADR-0041)

Só acrescenta:
- `ai_usage`: custo de cada chamada à IA, por empresa (RLS). Sem foto, sem resposta, sem dado
  pessoal.
- `ai_platform_months`: soma do custo do mês de todas as empresas, para o teto da plataforma
  (sem empresa, sem RLS, como `plans`).
- O limite `ia_fotos_mes` nos planos: 30 no teste grátis e 300 no padrão (decisão do dono,
  16/12/2026). Só onde o plano ainda não tem esse limite: o que a Central já gravou fica.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LIMITES = {"teste": 30, "padrao": 300}


def upgrade() -> None:
    op.create_table(
        "ai_usage",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("model", sa.String(60), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('foto_produto')", name="ck_ai_usage_kind"),
        sa.CheckConstraint("outcome IN ('ok', 'sem_resultado')", name="ck_ai_usage_outcome"),
        sa.CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND cache_read_tokens >= 0"
            " AND cache_write_tokens >= 0 AND cost_micro_usd >= 0",
            name="ck_ai_usage_positivos",
        ),
    )
    op.create_index("ix_ai_usage_tenant_mes", "ai_usage", ["tenant_id", "kind", "created_at"])
    enable_tenant_isolation("ai_usage")

    op.create_table(
        "ai_platform_months",
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("cost_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("extract(day FROM month) = 1", name="ck_ai_platform_months_dia_1"),
        sa.CheckConstraint(
            "cost_micro_usd >= 0 AND calls >= 0", name="ck_ai_platform_months_positivos"
        ),
    )

    for code, maximo in _LIMITES.items():
        op.execute(
            sa.text(
                "UPDATE plans"
                " SET limits = limits || jsonb_build_object('ia_fotos_mes', CAST(:m AS integer))"
                " WHERE code = :c AND NOT limits ? 'ia_fotos_mes'"
            ).bindparams(m=maximo, c=code)
        )


def downgrade() -> None:
    op.execute("UPDATE plans SET limits = limits - 'ia_fotos_mes'")
    op.drop_table("ai_platform_months")
    disable_tenant_isolation("ai_usage")
    op.drop_index("ix_ai_usage_tenant_mes", table_name="ai_usage")
    op.drop_table("ai_usage")
