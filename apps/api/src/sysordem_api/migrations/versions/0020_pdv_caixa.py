"""PDV: caixa, vendas do balcão e movimentos do caixa (POS-001, ADR-0035)

Só cria tabelas novas, com tenant_id e RLS. Nada existente muda.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("cash_sessions", "pos_sales", "cash_movements")
_METHODS = "'dinheiro', 'pix', 'cartao_debito', 'cartao_credito', 'outro'"


def upgrade() -> None:
    op.create_table(
        "cash_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("opening_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("opened_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("counted_cash", sa.Numeric(12, 2)),
        sa.Column("expected_cash", sa.Numeric(12, 2)),
        sa.Column("close_note", sa.String(200)),
        sa.UniqueConstraint("tenant_id", "id", name="uq_cash_sessions_tenant_id"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_cash_sessions_number"),
        sa.CheckConstraint("status IN ('aberto', 'fechado')", name="ck_cash_sessions_status"),
        sa.CheckConstraint(
            "(status = 'aberto') = (closed_at IS NULL)"
            " AND (status = 'aberto') = (counted_cash IS NULL)"
            " AND (status = 'aberto') = (expected_cash IS NULL)",
            name="ck_cash_sessions_fechamento",
        ),
        sa.CheckConstraint(
            "opening_amount >= 0 AND (counted_cash IS NULL OR counted_cash >= 0)",
            name="ck_cash_sessions_valores",
        ),
    )
    # Um caixa aberto por empresa (ADR-0035): abrir dois ao mesmo tempo esbarra aqui.
    op.create_index(
        "uq_cash_sessions_aberto",
        "cash_sessions",
        ["tenant_id"],
        unique=True,
        postgresql_where=sa.text("status = 'aberto'"),
    )
    op.create_table(
        "pos_sales",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("order_id", sa.Uuid(), primary_key=True),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("change_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_pos_sales_order"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "session_id"],
            ["cash_sessions.tenant_id", "cash_sessions.id"],
            name="fk_pos_sales_session",
        ),
        sa.CheckConstraint("change_amount >= 0", name="ck_pos_sales_troco"),
    )
    op.create_index("ix_pos_sales_session", "pos_sales", ["tenant_id", "session_id"])
    op.create_table(
        "cash_movements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        # Ordem de lançamento (várias formas da mesma venda têm o mesmo horário).
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("received", sa.Numeric(12, 2)),
        sa.Column("change_amount", sa.Numeric(12, 2)),
        sa.Column("installments", sa.SmallInteger()),
        sa.Column("nsu", sa.String(20)),
        sa.Column("authorization_code", sa.String(20)),
        sa.Column("note", sa.String(200)),
        sa.Column("order_id", sa.Uuid()),
        sa.Column("reason", sa.String(200)),
        sa.Column("idempotency_key", sa.String(100)),
        sa.Column("request_hash", sa.String(64)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "session_id"],
            ["cash_sessions.tenant_id", "cash_sessions.id"],
            name="fk_cash_movements_session",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["pos_sales.tenant_id", "pos_sales.order_id"],
            name="fk_cash_movements_sale",
        ),
        sa.CheckConstraint(
            "kind IN ('venda', 'estorno', 'suprimento', 'sangria')", name="ck_cash_movements_tipo"
        ),
        sa.CheckConstraint(f"method IN ({_METHODS})", name="ck_cash_movements_forma"),
        sa.CheckConstraint("amount > 0", name="ck_cash_movements_valor"),
        # Venda e estorno vêm de uma venda do PDV; sangria e suprimento são dinheiro, com motivo
        # e chave de idempotência.
        sa.CheckConstraint(
            "CASE WHEN kind IN ('venda', 'estorno') THEN order_id IS NOT NULL"
            " ELSE order_id IS NULL AND method = 'dinheiro' AND reason IS NOT NULL"
            " AND idempotency_key IS NOT NULL END",
            name="ck_cash_movements_origem",
        ),
        sa.CheckConstraint(
            "(method = 'dinheiro' AND kind = 'venda')"
            " OR (received IS NULL AND change_amount IS NULL)",
            name="ck_cash_movements_troco",
        ),
        sa.CheckConstraint(
            "installments IS NULL OR (method = 'cartao_credito' AND installments BETWEEN 1 AND 12)",
            name="ck_cash_movements_parcelas",
        ),
    )
    op.create_index("ix_cash_movements_session", "cash_movements", ["tenant_id", "session_id"])
    op.create_index(
        "ix_cash_movements_sale",
        "cash_movements",
        ["tenant_id", "order_id"],
        postgresql_where=sa.text("order_id IS NOT NULL"),
    )
    op.create_index(
        "uq_cash_movements_idempotencia",
        "cash_movements",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    op.drop_index("uq_cash_movements_idempotencia", table_name="cash_movements")
    op.drop_index("ix_cash_movements_sale", table_name="cash_movements")
    op.drop_index("ix_cash_movements_session", table_name="cash_movements")
    op.drop_table("cash_movements")
    op.drop_index("ix_pos_sales_session", table_name="pos_sales")
    op.drop_table("pos_sales")
    op.drop_index("uq_cash_sessions_aberto", table_name="cash_sessions")
    op.drop_table("cash_sessions")
