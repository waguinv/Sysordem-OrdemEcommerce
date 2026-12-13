"""expedição, parte A: tarefa de separação, leituras, faltas, volumes (FUL-001, ADR-0030)

Só cria tabelas novas, todas com tenant_id e RLS. Nada é apagado nem transformado.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "fulfillment_settings",
    "fulfillment_tasks",
    "fulfillment_items",
    "fulfillment_scans",
    "fulfillment_shortages",
    "fulfillment_packages",
)
STATUSES = (
    "'a_separar', 'separando', 'com_falta', 'a_conferir', 'conferindo', 'embalado', 'cancelado'"
)


def _tenant() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False)


def _ts(name: str, nullable: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "fulfillment_settings",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("scan_required", sa.Boolean(), nullable=False),
        _ts("updated_at"),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
    )
    op.create_table(
        "fulfillment_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(15), nullable=False),
        sa.Column("picker_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("packer_id", sa.Uuid(), sa.ForeignKey("users.id")),
        _ts("created_at"),
        _ts("picked_at", True),
        _ts("packed_at", True),
        _ts("cancelled_at", True),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_fulfillment_tasks_tenant_id"),
        # Uma tarefa por pedido: confirmação repetida (webhook reenviado) não duplica.
        sa.UniqueConstraint("tenant_id", "order_id", name="uq_fulfillment_tasks_pedido"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_fulfillment_tasks_order",
        ),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_fulfillment_tasks_status"),
        sa.CheckConstraint(
            "(status = 'cancelado') = (cancelled_at IS NOT NULL)",
            name="ck_fulfillment_tasks_cancelada",
        ),
    )
    op.create_index(
        "ix_fulfillment_tasks_fila", "fulfillment_tasks", ["tenant_id", "status", "created_at"]
    )
    op.create_table(
        "fulfillment_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("order_item_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("picked", sa.Numeric(12, 3), nullable=False),
        sa.Column("checked", sa.Numeric(12, 3), nullable=False),
        sa.Column("short", sa.Numeric(12, 3), nullable=False),
        sa.UniqueConstraint("task_id", "variant_id", name="uq_fulfillment_items_variante"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["fulfillment_tasks.tenant_id", "fulfillment_tasks.id"],
            name="fk_fulfillment_items_task",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_fulfillment_items_variant",
        ),
        # Nunca separa nem confere mais do que o pedido; conferido nunca passa do separado.
        sa.CheckConstraint(
            "quantity > 0 AND picked >= 0 AND checked >= 0 AND short >= 0 "
            "AND picked + short <= quantity AND checked <= picked",
            name="ck_fulfillment_items_quantidades",
        ),
    )
    op.create_table(
        "fulfillment_scans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(12), nullable=False),
        sa.Column("code", sa.String(40)),
        sa.Column("item_id", sa.Uuid()),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("manual", sa.Boolean(), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id")),
        _ts("created_at"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["fulfillment_tasks.tenant_id", "fulfillment_tasks.id"],
            name="fk_fulfillment_scans_task",
        ),
        sa.CheckConstraint(
            "stage IN ('separacao', 'conferencia')", name="ck_fulfillment_scans_stage"
        ),
    )
    op.create_index("ix_fulfillment_scans_task", "fulfillment_scans", ["task_id", "created_at"])
    op.create_table(
        "fulfillment_shortages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("fulfillment_items.id"), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("reason", sa.String(15), nullable=False),
        sa.Column("note", sa.String(200)),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        _ts("created_at"),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("users.id")),
        _ts("decided_at", True),
        sa.Column("movement_id", sa.Uuid(), sa.ForeignKey("stock_movements.id")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["fulfillment_tasks.tenant_id", "fulfillment_tasks.id"],
            name="fk_fulfillment_shortages_task",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_fulfillment_shortages_quantidade"),
        sa.CheckConstraint(
            "reason IN ('sem_saldo', 'avariado', 'nao_encontrado')",
            name="ck_fulfillment_shortages_motivo",
        ),
        sa.CheckConstraint(
            "status IN ('aberta', 'aguardando_reposicao', 'baixada')",
            name="ck_fulfillment_shortages_status",
        ),
        sa.CheckConstraint(
            "(status = 'aberta') = (decided_at IS NULL)", name="ck_fulfillment_shortages_decisao"
        ),
    )
    op.create_table(
        "fulfillment_packages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("weight_grams", sa.Integer()),
        sa.Column("height_cm", sa.Integer()),
        sa.Column("width_cm", sa.Integer()),
        sa.Column("length_cm", sa.Integer()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        _ts("created_at"),
        sa.UniqueConstraint("task_id", "number", name="uq_fulfillment_packages_numero"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["fulfillment_tasks.tenant_id", "fulfillment_tasks.id"],
            name="fk_fulfillment_packages_task",
        ),
        sa.CheckConstraint(
            "number BETWEEN 1 AND total AND total BETWEEN 1 AND 20",
            name="ck_fulfillment_packages_numero",
        ),
    )
    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    for table in reversed(TABLES):
        op.drop_table(table)
