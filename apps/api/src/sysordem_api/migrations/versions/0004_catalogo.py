"""catalogo com grade: atributos, categorias, produtos e variantes (CAT-001, ADR-0018)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "catalog_attributes",
    "catalog_attribute_values",
    "catalog_categories",
    "products",
    "product_attributes",
    "product_variants",
    "product_variant_values",
)
UNITS = "('un', 'par', 'cx', 'pct', 'kg', 'g', 'm', 'cm', 'l', 'ml')"
STATUS = "('ativo', 'inativo')"


def _id() -> sa.Column[Any]:
    return sa.Column("id", sa.Uuid(), primary_key=True)


def _tenant() -> sa.Column[Any]:
    return sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False)


def _ts(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _same_tenant_fk(cols: list[str], table: str, name: str) -> sa.ForeignKeyConstraint:
    """FK composta: a checagem de FK ignora o RLS; esta garante a mesma empresa."""
    return sa.ForeignKeyConstraint(
        ["tenant_id", *cols], [f"{table}.tenant_id", f"{table}.id"], name=name
    )


def upgrade() -> None:
    op.create_table(
        "catalog_attributes",
        _id(),
        _tenant(),
        sa.Column("name", sa.String(40), nullable=False),
        _ts("created_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_catalog_attributes_tenant_id"),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_catalog_attributes_nome "
        "ON catalog_attributes (tenant_id, lower(name))"
    )

    op.create_table(
        "catalog_attribute_values",
        _id(),
        _tenant(),
        sa.Column("attribute_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.String(40), nullable=False),
        sa.Column("swatch", sa.String(7), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_catalog_attribute_values_tenant_id"),
        _same_tenant_fk(
            ["attribute_id"], "catalog_attributes", "fk_catalog_attribute_values_attribute"
        ),
        sa.CheckConstraint("swatch ~ '^#[0-9A-Fa-f]{6}$'", name="ck_attribute_values_swatch"),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_catalog_attribute_values_valor "
        "ON catalog_attribute_values (attribute_id, lower(value))"
    )

    op.create_table(
        "catalog_categories",
        _id(),
        _tenant(),
        sa.Column("name", sa.String(60), nullable=False),
        _ts("created_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_catalog_categories_tenant_id"),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_catalog_categories_nome "
        "ON catalog_categories (tenant_id, lower(name))"
    )

    op.create_table(
        "products",
        _id(),
        _tenant(),
        sa.Column("code", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("unit", sa.String(5), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_products_code"),
        _same_tenant_fk(["category_id"], "catalog_categories", "fk_products_category"),
        sa.CheckConstraint(f"unit IN {UNITS}", name="ck_products_unit"),
        sa.CheckConstraint(f"status IN {STATUS}", name="ck_products_status"),
        sa.CheckConstraint("code > 0", name="ck_products_code"),
    )
    op.execute("CREATE INDEX ix_products_nome ON products (tenant_id, lower(name), id)")

    op.create_table(
        "product_attributes",
        sa.Column("product_id", sa.Uuid(), primary_key=True),
        sa.Column("attribute_id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("position", sa.Integer(), nullable=False),
        _same_tenant_fk(["product_id"], "products", "fk_product_attributes_product"),
        _same_tenant_fk(["attribute_id"], "catalog_attributes", "fk_product_attributes_attribute"),
    )

    op.create_table(
        "product_variants",
        _id(),
        _tenant(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("sku", sa.String(40), nullable=False),
        sa.Column("barcode", sa.String(14), nullable=True),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("option_key", sa.String(200), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_product_variants_tenant_id"),
        sa.UniqueConstraint("product_id", "option_key", name="uq_product_variants_combinacao"),
        _same_tenant_fk(["product_id"], "products", "fk_product_variants_product"),
        sa.CheckConstraint("price >= 0 AND (cost IS NULL OR cost >= 0)", name="ck_variants_money"),
        sa.CheckConstraint(f"status IN {STATUS}", name="ck_variants_status"),
    )
    # SKU e código de barras únicos POR EMPRESA (spec 04, regra 9).
    op.create_index(
        "uq_product_variants_sku", "product_variants", ["tenant_id", "sku"], unique=True
    )
    op.create_index(
        "uq_product_variants_barcode",
        "product_variants",
        ["tenant_id", "barcode"],
        unique=True,
        postgresql_where=sa.text("barcode IS NOT NULL"),
    )
    op.create_index("ix_product_variants_product", "product_variants", ["product_id"])

    op.create_table(
        "product_variant_values",
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        sa.Column("value_id", sa.Uuid(), primary_key=True),
        _tenant(),
        _same_tenant_fk(["variant_id"], "product_variants", "fk_product_variant_values_variant"),
        _same_tenant_fk(
            ["value_id"], "catalog_attribute_values", "fk_product_variant_values_value"
        ),
    )
    op.create_index("ix_product_variant_values_value", "product_variant_values", ["value_id"])

    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
        op.drop_table(table)
