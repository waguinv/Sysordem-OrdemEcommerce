"""estoque: depósitos, saldo, ledger de movimentos e reservas (INV-001, ADR-0019)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import APP_ROLE, disable_tenant_isolation, enable_tenant_isolation

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "stock_warehouses",
    "stock_balances",
    "stock_movements",
    "stock_movement_items",
    "stock_reservations",
    "stock_reservation_items",
)
LEDGER = ("stock_movements", "stock_movement_items")
TYPES = "('entrada', 'saida', 'ajuste', 'estorno', 'venda')"
RESERVATION_STATUS = "('ativa', 'confirmada', 'liberada', 'vencida')"


def _id() -> sa.Column[Any]:
    return sa.Column("id", sa.Uuid(), primary_key=True)


def _tenant() -> sa.Column[Any]:
    return sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False)


def _ts(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _qty(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.Numeric(12, 3), nullable=False)


def _same_tenant_fk(cols: list[str], table: str, name: str) -> sa.ForeignKeyConstraint:
    """FK composta: a checagem de FK ignora o RLS; esta garante a mesma empresa."""
    return sa.ForeignKeyConstraint(
        ["tenant_id", *cols], [f"{table}.tenant_id", f"{table}.id"], name=name
    )


def upgrade() -> None:
    op.create_table(
        "stock_warehouses",
        _id(),
        _tenant(),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        _ts("created_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_stock_warehouses_tenant_id"),
    )
    # Um depósito padrão por empresa: criar o Principal duas vezes, em corrida, falha aqui.
    op.execute(
        "CREATE UNIQUE INDEX uq_stock_warehouses_padrao ON stock_warehouses (tenant_id) "
        "WHERE is_default"
    )

    op.create_table(
        "stock_balances",
        sa.Column("warehouse_id", sa.Uuid(), primary_key=True),
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        _tenant(),
        _qty("on_hand"),
        _ts("updated_at"),
        _same_tenant_fk(["warehouse_id"], "stock_warehouses", "fk_stock_balances_warehouse"),
        _same_tenant_fk(["variant_id"], "product_variants", "fk_stock_balances_variant"),
        # Última barreira: mesmo com erro no serviço, o físico nunca fica negativo.
        sa.CheckConstraint("on_hand >= 0", name="ck_stock_balances_nao_negativo"),
    )
    op.create_index("ix_stock_balances_variant", "stock_balances", ["variant_id"])

    op.create_table(
        "stock_movements",
        _id(),
        _tenant(),
        sa.Column("warehouse_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("source_type", sa.String(30), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("reverses_id", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.String(100), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        _ts("created_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_stock_movements_tenant_id"),
        _same_tenant_fk(["warehouse_id"], "stock_warehouses", "fk_stock_movements_warehouse"),
        _same_tenant_fk(["reverses_id"], "stock_movements", "fk_stock_movements_reverses"),
        sa.CheckConstraint(f"type IN {TYPES}", name="ck_stock_movements_type"),
        sa.CheckConstraint(
            "(type = 'estorno') = (reverses_id IS NOT NULL)", name="ck_stock_movements_estorno"
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_stock_movements_idempotencia "
        "ON stock_movements (tenant_id, idempotency_key) WHERE idempotency_key IS NOT NULL"
    )
    # Cada movimento é estornado uma vez só.
    op.execute(
        "CREATE UNIQUE INDEX uq_stock_movements_estorno ON stock_movements (reverses_id) "
        "WHERE reverses_id IS NOT NULL"
    )
    op.create_index(
        "ix_stock_movements_tenant_criado", "stock_movements", ["tenant_id", "created_at"]
    )

    op.create_table(
        "stock_movement_items",
        sa.Column("movement_id", sa.Uuid(), primary_key=True),
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        _tenant(),
        _qty("quantity"),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=True),
        _qty("on_hand_after"),
        _same_tenant_fk(["movement_id"], "stock_movements", "fk_stock_movement_items_movement"),
        _same_tenant_fk(["variant_id"], "product_variants", "fk_stock_movement_items_variant"),
        sa.CheckConstraint("quantity <> 0", name="ck_stock_movement_items_nao_zero"),
        sa.CheckConstraint(
            "unit_cost IS NULL OR unit_cost >= 0", name="ck_stock_movement_items_custo"
        ),
    )
    op.create_index("ix_stock_movement_items_variant", "stock_movement_items", ["variant_id"])

    op.create_table(
        "stock_reservations",
        _id(),
        _tenant(),
        sa.Column("warehouse_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        _ts("expires_at"),
        sa.Column("movement_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        _ts("created_at"),
        _ts("closed_at", nullable=True),
        sa.UniqueConstraint("tenant_id", "id", name="uq_stock_reservations_tenant_id"),
        # Uma reserva por origem (o pedido reserva uma vez; reenvio devolve a mesma).
        sa.UniqueConstraint(
            "tenant_id", "source_type", "source_id", name="uq_stock_reservations_origem"
        ),
        _same_tenant_fk(["warehouse_id"], "stock_warehouses", "fk_stock_reservations_warehouse"),
        _same_tenant_fk(["movement_id"], "stock_movements", "fk_stock_reservations_movement"),
        sa.CheckConstraint(f"status IN {RESERVATION_STATUS}", name="ck_stock_reservations_status"),
    )
    op.execute(
        "CREATE INDEX ix_stock_reservations_ativas ON stock_reservations (tenant_id, expires_at) "
        "WHERE status = 'ativa'"
    )

    op.create_table(
        "stock_reservation_items",
        sa.Column("reservation_id", sa.Uuid(), primary_key=True),
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        _tenant(),
        _qty("quantity"),
        _same_tenant_fk(
            ["reservation_id"], "stock_reservations", "fk_stock_reservation_items_reservation"
        ),
        _same_tenant_fk(["variant_id"], "product_variants", "fk_stock_reservation_items_variant"),
        sa.CheckConstraint("quantity > 0", name="ck_stock_reservation_items_positiva"),
    )
    op.create_index("ix_stock_reservation_items_variant", "stock_reservation_items", ["variant_id"])

    for table in TABLES:
        enable_tenant_isolation(table)

    # Ledger somente inclusão, como o audit_log: o papel da API só lê e insere, e um gatilho
    # recusa UPDATE e DELETE de qualquer papel. Correção é sempre um movimento novo.
    op.execute(
        "CREATE FUNCTION stock_ledger_imutavel() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN RAISE EXCEPTION 'movimento de estoque não se altera: lance um estorno' "
        "USING ERRCODE = 'insufficient_privilege'; END $$"
    )
    for table in LEDGER:
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM {APP_ROLE}")
        op.execute(
            f"CREATE TRIGGER {table}_imutavel BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION stock_ledger_imutavel()"
        )


def downgrade() -> None:
    for table in LEDGER:
        op.execute(f"DROP TRIGGER {table}_imutavel ON {table}")
    op.execute("DROP FUNCTION stock_ledger_imutavel()")
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
        op.drop_table(table)
