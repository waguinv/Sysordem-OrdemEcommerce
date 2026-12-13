"""WhatsApp da loja para as mensagens por link (MSG-001, ADR-0027)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "messaging_settings",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("whatsapp_number", sa.String(11)),
        sa.Column("mode", sa.String(10), nullable=False, server_default="link"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            "whatsapp_number ~ '^[1-9][0-9]{9,10}$'", name="ck_messaging_settings_whatsapp"
        ),
        sa.CheckConstraint("mode IN ('link')", name="ck_messaging_settings_mode"),
    )
    enable_tenant_isolation("messaging_settings")


def downgrade() -> None:
    disable_tenant_isolation("messaging_settings")
    op.drop_table("messaging_settings")
