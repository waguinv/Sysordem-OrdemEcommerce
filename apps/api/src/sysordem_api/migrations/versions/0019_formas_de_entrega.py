"""formas de entrega por empresa (SHP-002, ADR-0034)

Só cria tabelas novas, com tenant_id e RLS. Nada existente muda.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("delivery_settings", "delivery_zones")
_CEP = "'^[0-9]{8}$'"


def upgrade() -> None:
    op.create_table(
        "delivery_settings",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("pickup_enabled", sa.Boolean(), nullable=False),
        sa.Column("pickup_instructions", sa.String(300)),
        sa.Column("pickup_ready_days", sa.SmallInteger(), nullable=False),
        sa.Column("local_enabled", sa.Boolean(), nullable=False),
        sa.Column("carrier_enabled", sa.Boolean(), nullable=False),
        sa.Column("carrier_services", postgresql.ARRAY(sa.String(20)), nullable=False),
        sa.Column("carrier_extra_fee", sa.Numeric(12, 2), nullable=False),
        sa.Column("carrier_extra_days", sa.SmallInteger(), nullable=False),
        sa.Column("free_min_amount", sa.Numeric(12, 2)),
        sa.Column("free_applies_to", postgresql.ARRAY(sa.String(20)), nullable=False),
        sa.Column("package_weight_grams", sa.Integer()),
        sa.Column("package_height_cm", sa.SmallInteger()),
        sa.Column("package_width_cm", sa.SmallInteger()),
        sa.Column("package_length_cm", sa.SmallInteger()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            "pickup_ready_days BETWEEN 0 AND 30 AND carrier_extra_days BETWEEN 0 AND 30",
            name="ck_delivery_settings_dias",
        ),
        sa.CheckConstraint(
            "carrier_extra_fee >= 0 AND (free_min_amount IS NULL OR free_min_amount >= 0)",
            name="ck_delivery_settings_valores",
        ),
        sa.CheckConstraint(
            "free_applies_to <@ ARRAY['entrega_propria', 'transportadora']::varchar[]",
            name="ck_delivery_settings_gratis",
        ),
        sa.CheckConstraint(
            "num_nonnulls(package_weight_grams, package_height_cm, package_width_cm, "
            "package_length_cm) IN (0, 4)",
            name="ck_delivery_settings_pacote",
        ),
    )
    op.create_table(
        "delivery_zones",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("zip_start", sa.String(8), nullable=False),
        sa.Column("zip_end", sa.String(8), nullable=False),
        sa.Column("fee", sa.Numeric(12, 2), nullable=False),
        sa.Column("days_min", sa.SmallInteger(), nullable=False),
        sa.Column("days_max", sa.SmallInteger(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            f"zip_start ~ {_CEP} AND zip_end ~ {_CEP} AND zip_start <= zip_end",
            name="ck_delivery_zones_cep",
        ),
        sa.CheckConstraint(
            "fee >= 0 AND days_min BETWEEN 0 AND 30 AND days_max BETWEEN days_min AND 30",
            name="ck_delivery_zones_valores",
        ),
    )
    op.create_index("ix_delivery_zones_tenant_cep", "delivery_zones", ["tenant_id", "zip_start"])
    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    op.drop_index("ix_delivery_zones_tenant_cep", table_name="delivery_zones")
    for table in reversed(TABLES):
        op.drop_table(table)
