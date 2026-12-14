"""automações: configuração, caixa de saída e estoque baixo avisado (AUT-001, ADR-0036)

Só cria tabelas novas, com tenant_id e RLS. Nada existente muda.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("automation_settings", "automation_events", "automation_low_stock")
_EVENTOS = "'pedido.novo', 'pagamento.confirmado', 'estoque.baixo', 'resumo.diario'"


def upgrade() -> None:
    op.create_table(
        "automation_settings",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("events", postgresql.ARRAY(sa.String(30)), nullable=False),
        sa.Column("notify_email", sa.String(320)),
        sa.Column("low_stock_threshold", sa.SmallInteger(), nullable=False),
        sa.Column("daily_summary_hour", sa.SmallInteger(), nullable=False),
        sa.Column("last_summary_on", sa.Date()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            f"events <@ ARRAY[{_EVENTOS}]::varchar[]", name="ck_automation_settings_eventos"
        ),
        sa.CheckConstraint(
            "low_stock_threshold BETWEEN 0 AND 999 AND daily_summary_hour BETWEEN 0 AND 23",
            name="ck_automation_settings_valores",
        ),
        sa.CheckConstraint(
            "NOT enabled OR notify_email IS NOT NULL", name="ck_automation_settings_email"
        ),
    )
    op.create_table(
        "automation_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("type", sa.String(30), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("last_error", sa.String(60)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(f"type IN ({_EVENTOS}, 'teste')", name="ck_automation_events_tipo"),
        sa.CheckConstraint(
            "(status = 'pendente' AND next_attempt_at IS NOT NULL AND delivered_at IS NULL)"
            " OR (status = 'entregue' AND next_attempt_at IS NULL AND delivered_at IS NOT NULL)"
            " OR (status = 'falhou' AND next_attempt_at IS NULL AND delivered_at IS NULL)",
            name="ck_automation_events_situacao",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_automation_events_tentativas"),
    )
    op.create_index("ix_automation_events_tenant_seq", "automation_events", ["tenant_id", "seq"])
    op.create_index(
        "ix_automation_events_pendentes",
        "automation_events",
        ["tenant_id", "next_attempt_at"],
        postgresql_where=sa.text("status = 'pendente'"),
    )
    op.create_table(
        "automation_low_stock",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_automation_low_stock_variante",
            ondelete="CASCADE",
        ),
    )
    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    op.drop_table("automation_low_stock")
    op.drop_index("ix_automation_events_pendentes", table_name="automation_events")
    op.drop_index("ix_automation_events_tenant_seq", table_name="automation_events")
    op.drop_table("automation_events")
    op.drop_table("automation_settings")
