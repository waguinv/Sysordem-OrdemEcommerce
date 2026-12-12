"""clientes, endereços e fornecedores (CUS-001, ADR-0021)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("customers", "customer_addresses", "suppliers")


def _common(table: str) -> list[Any]:
    """Colunas e travas comuns a cliente e fornecedor."""
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("kind", sa.String(2), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("trade_name", sa.String(120), nullable=True),
        sa.Column("document", sa.String(14), nullable=True),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("phone", sa.String(11), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id"),
        sa.CheckConstraint("kind IN ('pf', 'pj')", name=f"ck_{table}_kind"),
        sa.CheckConstraint("status IN ('ativo', 'inativo')", name=f"ck_{table}_status"),
        # Formato guardado: CPF 11 dígitos; CNPJ 12 letras/dígitos + 2 dígitos (alfanumérico).
        sa.CheckConstraint(
            "document IS NULL OR (kind = 'pf' AND document ~ '^[0-9]{11}$') "
            "OR (kind = 'pj' AND document ~ '^[0-9A-Z]{12}[0-9]{2}$')",
            name=f"ck_{table}_documento",
        ),
        sa.CheckConstraint(
            "phone IS NULL OR phone ~ '^[1-9][0-9]{9,10}$'", name=f"ck_{table}_fone"
        ),
    ]


def _indexes(table: str) -> None:
    op.execute(
        f"CREATE UNIQUE INDEX uq_{table}_documento ON {table} (tenant_id, document) "
        "WHERE document IS NOT NULL"
    )
    op.execute(f"CREATE INDEX ix_{table}_nome ON {table} (tenant_id, lower(name), id)")


def upgrade() -> None:
    op.create_table(
        "customers",
        *_common("customers"),
        sa.Column("phone_is_whatsapp", sa.Boolean(), nullable=False),
        sa.Column("accepts_marketing", sa.Boolean(), nullable=False),
        sa.Column("marketing_consent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("price_list_id", sa.Uuid(), nullable=True),
        sa.Column("anonymized_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "price_list_id"],
            ["price_lists.tenant_id", "price_lists.id"],
            name="fk_customers_price_list",
        ),
        # Anonimizado não guarda dado pessoal nem fica ativo.
        sa.CheckConstraint(
            "anonymized_at IS NULL OR (status = 'inativo' AND document IS NULL AND email IS NULL"
            " AND phone IS NULL AND notes IS NULL AND trade_name IS NULL)",
            name="ck_customers_anonimizado",
        ),
    )
    _indexes("customers")

    op.create_table(
        "customer_addresses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(30), nullable=True),
        sa.Column("zip_code", sa.String(8), nullable=False),
        sa.Column("street", sa.String(120), nullable=False),
        sa.Column("number", sa.String(10), nullable=False),
        sa.Column("complement", sa.String(60), nullable=True),
        sa.Column("district", sa.String(60), nullable=False),
        sa.Column("city", sa.String(60), nullable=False),
        sa.Column("state", sa.String(2), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_addresses_customer",
        ),
        sa.CheckConstraint("zip_code ~ '^[0-9]{8}$'", name="ck_customer_addresses_cep"),
    )
    op.create_index("ix_customer_addresses_customer", "customer_addresses", ["customer_id"])
    op.execute(
        "CREATE UNIQUE INDEX uq_customer_addresses_principal ON customer_addresses (customer_id) "
        "WHERE is_default"
    )

    op.create_table(
        "suppliers",
        *_common("suppliers"),
        sa.Column("contact_name", sa.String(80), nullable=True),
    )
    _indexes("suppliers")

    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
        op.drop_table(table)
