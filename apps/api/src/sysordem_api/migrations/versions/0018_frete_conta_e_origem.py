"""frete, parte A: conta do provedor e CEP de origem (SHP-001, ADR-0032)

Só cria tabelas novas, com tenant_id e RLS. Nada existente muda.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("shipping_accounts", "shipping_settings")


def upgrade() -> None:
    op.create_table(
        "shipping_accounts",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("external_user_id", sa.String(40), nullable=False),
        sa.Column("account_label", sa.String(120)),
        sa.Column("live_mode", sa.Boolean(), nullable=False),
        sa.Column("key_id", sa.String(20), nullable=False),
        sa.Column("access_token_enc", sa.LargeBinary(), nullable=False),
        sa.Column("refresh_token_enc", sa.LargeBinary(), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("connected_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('conectada', 'expirada')", name="ck_shipping_accounts_status"
        ),
        sa.CheckConstraint("provider IN ('melhorenvio')", name="ck_shipping_accounts_provider"),
    )
    op.create_table(
        "shipping_settings",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("origin_zip_code", sa.String(8)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.CheckConstraint("origin_zip_code ~ '^[0-9]{8}$'", name="ck_shipping_settings_cep"),
    )
    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    for table in reversed(TABLES):
        op.drop_table(table)
