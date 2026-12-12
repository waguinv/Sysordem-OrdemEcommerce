"""preços: listas de atacado e personalizadas com preço por variante (PRI-001, ADR-0020)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("price_lists", "price_list_items")


def upgrade() -> None:
    op.create_table(
        "price_lists",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("kind", sa.String(15), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("min_quantity", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_price_lists_tenant_id"),
        sa.CheckConstraint("kind IN ('atacado', 'personalizada')", name="ck_price_lists_kind"),
        sa.CheckConstraint("status IN ('ativa', 'inativa')", name="ck_price_lists_status"),
        # Mínimo só (e sempre) no atacado.
        sa.CheckConstraint(
            "(kind = 'atacado') = (min_quantity IS NOT NULL) "
            "AND (min_quantity IS NULL OR min_quantity >= 1)",
            name="ck_price_lists_minimo",
        ),
    )
    # Nome único por empresa, sem diferenciar maiúsculas.
    op.execute("CREATE UNIQUE INDEX uq_price_lists_nome ON price_lists (tenant_id, lower(name))")
    # Uma lista de atacado por empresa: criar duas, em corrida, falha aqui.
    op.execute(
        "CREATE UNIQUE INDEX uq_price_lists_atacado ON price_lists (tenant_id) "
        "WHERE kind = 'atacado'"
    )

    op.create_table(
        "price_list_items",
        sa.Column("price_list_id", sa.Uuid(), primary_key=True),
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "price_list_id"],
            ["price_lists.tenant_id", "price_lists.id"],
            name="fk_price_list_items_list",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_price_list_items_variant",
        ),
        sa.CheckConstraint("price > 0", name="ck_price_list_items_positivo"),
    )
    op.create_index("ix_price_list_items_variant", "price_list_items", ["variant_id"])

    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
        op.drop_table(table)
