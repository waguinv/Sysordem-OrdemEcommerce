"""verificação em duas etapas (FND-003, ADR-0039)

Só acrescenta: colunas novas (todas vazias) em users e user_sessions e duas tabelas novas.
Nada existente é apagado ou transformado. Usuário e sessão não têm empresa: sem RLS, como
as tabelas de login (ADR-0016).

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_secret_enc", sa.LargeBinary()))
    op.add_column("users", sa.Column("mfa_pending_enc", sa.LargeBinary()))
    op.add_column("users", sa.Column("mfa_enabled_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("mfa_last_step", sa.BigInteger()))
    op.create_check_constraint(
        "ck_users_mfa_consistente",
        "users",
        "(mfa_enabled_at IS NULL) = (mfa_secret_enc IS NULL)",
    )
    op.add_column("user_sessions", sa.Column("mfa_verified_at", sa.DateTime(timezone=True)))

    op.create_table(
        "user_recovery_codes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("code_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "uq_user_recovery_codes_hash", "user_recovery_codes", ["code_hash"], unique=True
    )
    op.create_index("ix_user_recovery_codes_user_id", "user_recovery_codes", ["user_id"])

    op.create_table(
        "user_security_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("session_id", sa.Uuid()),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('mfa.ativada', 'mfa.desativada', 'mfa.codigos_gerados', "
            "'mfa.codigo_recuperacao_usado')",
            name="ck_user_security_events_acao",
        ),
    )
    op.create_index(
        "ix_user_security_events_user", "user_security_events", ["user_id", "occurred_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_user_security_events_user", table_name="user_security_events")
    op.drop_table("user_security_events")
    op.drop_index("ix_user_recovery_codes_user_id", table_name="user_recovery_codes")
    op.drop_index("uq_user_recovery_codes_hash", table_name="user_recovery_codes")
    op.drop_table("user_recovery_codes")
    op.drop_column("user_sessions", "mfa_verified_at")
    op.drop_constraint("ck_users_mfa_consistente", "users", type_="check")
    op.drop_column("users", "mfa_last_step")
    op.drop_column("users", "mfa_enabled_at")
    op.drop_column("users", "mfa_pending_enc")
    op.drop_column("users", "mfa_secret_enc")
