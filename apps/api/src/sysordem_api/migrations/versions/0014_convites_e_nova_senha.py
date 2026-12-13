"""convites para a empresa e links de troca de senha (FND-004, ADR-0028)

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenant_invites",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("invited_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("email_sent_at", sa.DateTime(timezone=True)),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("accepted_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("token_hash", name="uq_tenant_invites_token"),
        sa.CheckConstraint(
            "role IN ('dono', 'administrador', 'equipe')", name="ck_tenant_invites_role"
        ),
        sa.CheckConstraint("email = lower(email)", name="ck_tenant_invites_email"),
        sa.CheckConstraint("octet_length(token_hash) = 32", name="ck_tenant_invites_token"),
        sa.CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL", name="ck_tenant_invites_um_fim"
        ),
        sa.CheckConstraint(
            "(accepted_at IS NULL) = (accepted_by IS NULL)", name="ck_tenant_invites_aceite"
        ),
    )
    op.create_index(
        "uq_tenant_invites_pendente",
        "tenant_invites",
        ["tenant_id", "email"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
    )
    enable_tenant_isolation("tenant_invites")
    # Sem empresa ativa (tela de aceite), só a linha do token informado fica visível.
    op.execute(
        "CREATE POLICY consulta_convite ON tenant_invites FOR SELECT USING ("
        "token_hash = decode(NULLIF(current_setting('app.invite_token_hash', true), ''), 'hex'))"
    )

    op.create_table(
        "password_resets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("token_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("token_hash", name="uq_password_resets_token"),
        sa.CheckConstraint("octet_length(token_hash) = 32", name="ck_password_resets_token"),
    )
    op.create_index("ix_password_resets_user", "password_resets", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_password_resets_user", table_name="password_resets")
    op.drop_table("password_resets")
    op.execute("DROP POLICY consulta_convite ON tenant_invites")
    disable_tenant_isolation("tenant_invites")
    op.drop_index("uq_tenant_invites_pendente", table_name="tenant_invites")
    op.drop_table("tenant_invites")
