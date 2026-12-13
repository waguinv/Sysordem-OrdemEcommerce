"""expedição, parte B: romaneio e código de retirada (FUL-001, ADR-0031)

Cria duas tabelas (com tenant_id e RLS) e acrescenta colunas e estados em fulfillment_tasks.
Nenhum dado existente muda. Descer recusa se já houver tarefa despachada ou retirada.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("fulfillment_manifests", "fulfillment_manifest_packages")
OLD = "'a_separar', 'separando', 'com_falta', 'a_conferir', 'conferindo', 'embalado', 'cancelado'"
NEW = OLD + ", 'despachado', 'retirado'"


def _tenant() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False)


def _ts(name: str, nullable: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _user(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("users.id"))


def upgrade() -> None:
    op.add_column("fulfillment_tasks", sa.Column("pickup_code", sa.String(6)))
    op.add_column("fulfillment_tasks", _ts("finished_at", True))
    op.add_column("fulfillment_tasks", _user("finished_by"))
    op.drop_constraint("ck_fulfillment_tasks_status", "fulfillment_tasks", type_="check")
    op.create_check_constraint(
        "ck_fulfillment_tasks_status", "fulfillment_tasks", f"status IN ({NEW})"
    )
    op.create_check_constraint(
        "ck_fulfillment_tasks_concluida",
        "fulfillment_tasks",
        "(status IN ('despachado', 'retirado')) = (finished_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_fulfillment_tasks_codigo", "fulfillment_tasks", "pickup_code ~ '^[0-9]{6}$'"
    )
    # Código de retirada único entre as retiradas pendentes da empresa.
    op.create_index(
        "uq_fulfillment_tasks_codigo_retirada",
        "fulfillment_tasks",
        ["tenant_id", "pickup_code"],
        unique=True,
        postgresql_where=sa.text("status = 'embalado' AND pickup_code IS NOT NULL"),
    )
    op.create_table(
        "fulfillment_manifests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("carrier", sa.String(60), nullable=False),
        sa.Column("note", sa.String(200)),
        sa.Column("status", sa.String(12), nullable=False),
        _user("created_by"),
        _ts("created_at"),
        _user("dispatched_by"),
        _ts("dispatched_at", True),
        sa.Column("received_by", sa.String(80)),
        _user("cancelled_by"),
        _ts("cancelled_at", True),
        sa.Column("cancel_reason", sa.String(200)),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_fulfillment_manifests_tenant_id"),
        sa.CheckConstraint(
            "status IN ('aberto', 'despachado', 'cancelado')",
            name="ck_fulfillment_manifests_status",
        ),
        sa.CheckConstraint(
            "(status = 'despachado') = (dispatched_at IS NOT NULL)",
            name="ck_fulfillment_manifests_despacho",
        ),
        sa.CheckConstraint(
            "(status = 'cancelado') = (cancelled_at IS NOT NULL)",
            name="ck_fulfillment_manifests_cancelado",
        ),
    )
    op.create_index(
        "ix_fulfillment_manifests_lista", "fulfillment_manifests", ["tenant_id", "created_at"]
    )
    op.create_table(
        "fulfillment_manifest_packages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _tenant(),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column(
            "package_id", sa.Uuid(), sa.ForeignKey("fulfillment_packages.id"), nullable=False
        ),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        _user("scanned_by"),
        _ts("scanned_at"),
        sa.UniqueConstraint("manifest_id", "package_id", name="uq_fulfillment_manifest_packages"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "manifest_id"],
            ["fulfillment_manifests.tenant_id", "fulfillment_manifests.id"],
            name="fk_fulfillment_manifest_packages_manifest",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_fulfillment_manifest_packages_order",
        ),
    )
    # Um volume só pode estar em um romaneio ativo (aberto ou despachado).
    op.create_index(
        "uq_fulfillment_manifest_packages_ativo",
        "fulfillment_manifest_packages",
        ["package_id"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.create_index(
        "ix_fulfillment_manifest_packages_pedido",
        "fulfillment_manifest_packages",
        ["tenant_id", "order_id"],
    )
    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    finished = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*) FROM fulfillment_tasks WHERE status IN ('despachado', 'retirado')"
            )
        )
        .scalar_one()
    )
    if finished:
        raise RuntimeError(
            "Há tarefas despachadas ou retiradas: descer a 0017 apagaria esse registro."
        )
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    for table in reversed(TABLES):
        op.drop_table(table)
    op.drop_index("uq_fulfillment_tasks_codigo_retirada", table_name="fulfillment_tasks")
    op.drop_constraint("ck_fulfillment_tasks_codigo", "fulfillment_tasks", type_="check")
    op.drop_constraint("ck_fulfillment_tasks_concluida", "fulfillment_tasks", type_="check")
    op.drop_constraint("ck_fulfillment_tasks_status", "fulfillment_tasks", type_="check")
    op.create_check_constraint(
        "ck_fulfillment_tasks_status", "fulfillment_tasks", f"status IN ({OLD})"
    )
    op.drop_column("fulfillment_tasks", "finished_by")
    op.drop_column("fulfillment_tasks", "finished_at")
    op.drop_column("fulfillment_tasks", "pickup_code")
