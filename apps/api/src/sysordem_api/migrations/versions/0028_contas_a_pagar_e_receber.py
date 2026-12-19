"""Financeiro: contas a pagar e a receber, parcelas, baixas e estornos (FIN-001, ADR-0046)

Só cria tabelas novas, com tenant_id e RLS. Nada existente muda.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("finance_categories", "finance_entries", "finance_installments", "finance_payments")
_METHODS = (
    "'dinheiro', 'pix', 'cartao_debito', 'cartao_credito', 'boleto', 'transferencia', 'outro'"
)


def upgrade() -> None:
    op.create_table(
        "finance_categories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_finance_categories_tenant_id"),
        sa.UniqueConstraint("tenant_id", "id", "kind", name="uq_finance_categories_tipo"),
        sa.CheckConstraint("kind IN ('pagar', 'receber')", name="ck_finance_categories_tipo"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_finance_categories_nome"),
    )
    op.create_index(
        "uq_finance_categories_nome",
        "finance_categories",
        ["tenant_id", "kind", sa.text("lower(name)")],
        unique=True,
    )
    op.create_table(
        "finance_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("description", sa.String(120), nullable=False),
        sa.Column("category_id", sa.Uuid()),
        sa.Column("customer_id", sa.Uuid()),
        sa.Column("supplier_id", sa.Uuid()),
        sa.Column("document", sa.String(40)),
        sa.Column("notes", sa.String(500)),
        sa.Column("total", sa.Numeric(12, 2), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("cancel_reason", sa.String(200)),
        sa.UniqueConstraint("tenant_id", "id", name="uq_finance_entries_tenant_id"),
        # A categoria tem de ser da mesma empresa e do mesmo tipo da conta.
        sa.ForeignKeyConstraint(
            ["tenant_id", "category_id", "kind"],
            [
                "finance_categories.tenant_id",
                "finance_categories.id",
                "finance_categories.kind",
            ],
            name="fk_finance_entries_categoria",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_finance_entries_cliente",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "supplier_id"],
            ["suppliers.tenant_id", "suppliers.id"],
            name="fk_finance_entries_fornecedor",
        ),
        sa.CheckConstraint("kind IN ('pagar', 'receber')", name="ck_finance_entries_tipo"),
        sa.CheckConstraint("total > 0", name="ck_finance_entries_total"),
        # Cliente só em conta a receber; fornecedor só em conta a pagar.
        sa.CheckConstraint(
            "(kind = 'receber' OR customer_id IS NULL) AND (kind = 'pagar' OR supplier_id IS NULL)",
            name="ck_finance_entries_pessoa",
        ),
        sa.CheckConstraint(
            "(cancelled_at IS NULL) = (cancel_reason IS NULL)",
            name="ck_finance_entries_cancelamento",
        ),
    )
    op.create_index(
        "uq_finance_entries_idempotencia",
        "finance_entries",
        ["tenant_id", "idempotency_key"],
        unique=True,
    )
    op.create_table(
        "finance_installments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.SmallInteger(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("paid_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_finance_installments_tenant_id"),
        sa.UniqueConstraint("tenant_id", "entry_id", "number", name="uq_finance_installments_num"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "entry_id"],
            ["finance_entries.tenant_id", "finance_entries.id"],
            name="fk_finance_installments_conta",
        ),
        sa.CheckConstraint("number BETWEEN 1 AND 36", name="ck_finance_installments_numero"),
        sa.CheckConstraint("amount > 0", name="ck_finance_installments_valor"),
        sa.CheckConstraint(
            "paid_amount >= 0 AND paid_amount <= amount", name="ck_finance_installments_pago"
        ),
        sa.CheckConstraint(
            "status IN ('aberta', 'paga', 'cancelada')", name="ck_finance_installments_situacao"
        ),
        # Paga = tudo pago; cancelada não tem nada pago em vigor.
        sa.CheckConstraint(
            "(status = 'paga') = (paid_amount = amount)"
            " AND (status <> 'cancelada' OR paid_amount = 0)",
            name="ck_finance_installments_coerente",
        ),
    )
    op.create_index(
        "ix_finance_installments_vencimento",
        "finance_installments",
        ["tenant_id", "status", "due_date"],
    )
    op.create_table(
        "finance_payments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("installment_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("method", sa.String(20)),
        sa.Column("note", sa.String(200)),
        sa.Column("reverses_id", sa.Uuid()),
        sa.Column("reason", sa.String(200)),
        sa.Column("idempotency_key", sa.String(100)),
        sa.Column("request_hash", sa.String(64)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_finance_payments_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "installment_id"],
            ["finance_installments.tenant_id", "finance_installments.id"],
            name="fk_finance_payments_parcela",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reverses_id"],
            ["finance_payments.tenant_id", "finance_payments.id"],
            name="fk_finance_payments_estorno",
        ),
        sa.CheckConstraint("kind IN ('baixa', 'estorno')", name="ck_finance_payments_tipo"),
        sa.CheckConstraint("amount > 0", name="ck_finance_payments_valor"),
        sa.CheckConstraint(
            f"method IS NULL OR method IN ({_METHODS})", name="ck_finance_payments_forma"
        ),
        # Baixa tem forma e chave de idempotência; estorno aponta a baixa e tem motivo.
        sa.CheckConstraint(
            "CASE WHEN kind = 'baixa' THEN method IS NOT NULL AND reverses_id IS NULL"
            " AND reason IS NULL AND idempotency_key IS NOT NULL"
            " ELSE reverses_id IS NOT NULL AND reason IS NOT NULL AND method IS NULL END",
            name="ck_finance_payments_origem",
        ),
    )
    op.create_index(
        "ix_finance_payments_parcela", "finance_payments", ["tenant_id", "installment_id"]
    )
    # Cada baixa só se estorna uma vez.
    op.create_index(
        "uq_finance_payments_estorno",
        "finance_payments",
        ["reverses_id"],
        unique=True,
        postgresql_where=sa.text("reverses_id IS NOT NULL"),
    )
    op.create_index(
        "uq_finance_payments_idempotencia",
        "finance_payments",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    op.drop_index("uq_finance_payments_idempotencia", table_name="finance_payments")
    op.drop_index("uq_finance_payments_estorno", table_name="finance_payments")
    op.drop_index("ix_finance_payments_parcela", table_name="finance_payments")
    op.drop_table("finance_payments")
    op.drop_index("ix_finance_installments_vencimento", table_name="finance_installments")
    op.drop_table("finance_installments")
    op.drop_index("uq_finance_entries_idempotencia", table_name="finance_entries")
    op.drop_table("finance_entries")
    op.drop_index("uq_finance_categories_nome", table_name="finance_categories")
    op.drop_table("finance_categories")
