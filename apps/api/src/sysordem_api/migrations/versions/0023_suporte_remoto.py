"""suporte remoto: pedidos ao SysOrdem Remote Support (SUP-001 parte B, ADR-0038)

Só cria uma tabela nova, com tenant_id e RLS. Nada existente muda. O link da página de suporte
não é guardado (leva o acesso).

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "remote_support_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("requester_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("ticket_number", sa.Integer()),
        sa.Column("link_expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_remote_support_requests_abertos",
        "remote_support_requests",
        ["tenant_id", "created_at"],
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    enable_tenant_isolation("remote_support_requests")


def downgrade() -> None:
    disable_tenant_isolation("remote_support_requests")
    op.drop_index("ix_remote_support_requests_abertos", table_name="remote_support_requests")
    op.drop_table("remote_support_requests")
