"""trilha de auditoria append-only (AUD-001)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from sysordem_api.migrations.rls import APP_ROLE, disable_tenant_isolation, enable_tenant_isolation

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("origin", sa.String(20), nullable=False),
        sa.Column("request_id", sa.String(32), nullable=True),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("changes", JSONB(), nullable=True),
        sa.CheckConstraint("origin IN ('api', 'cli', 'worker')", name="ck_audit_log_origin"),
    )
    op.create_index("ix_audit_log_tenant_ocorrido", "audit_log", ["tenant_id", "occurred_at"])
    enable_tenant_isolation("audit_log")

    # Append-only em duas camadas: o papel da API só lê e insere, e um gatilho recusa
    # UPDATE e DELETE de qualquer papel (inclusive do dono, por engano numa migração).
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM {APP_ROLE}")
    op.execute(
        "CREATE FUNCTION audit_log_imutavel() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN RAISE EXCEPTION 'audit_log é somente inclusão (append-only)' "
        "USING ERRCODE = 'insufficient_privilege'; END $$"
    )
    op.execute(
        "CREATE TRIGGER audit_log_imutavel BEFORE UPDATE OR DELETE ON audit_log "
        "FOR EACH ROW EXECUTE FUNCTION audit_log_imutavel()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_log_imutavel ON audit_log")
    op.execute("DROP FUNCTION audit_log_imutavel()")
    disable_tenant_isolation("audit_log")
    op.drop_table("audit_log")
