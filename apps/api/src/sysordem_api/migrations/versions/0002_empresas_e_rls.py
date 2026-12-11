"""empresas, vinculos, papel da aplicacao e RLS (TEN-001, ADR-0016)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import APP_ROLE

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Funções de contexto: sem contexto devolvem NULL e nenhuma política passa.
    op.execute(
        "CREATE FUNCTION app_tenant_id() RETURNS uuid LANGUAGE sql STABLE AS "
        "$$ SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid $$"
    )
    op.execute(
        "CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE AS "
        "$$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$"
    )

    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("uq_tenants_slug", "tenants", ["slug"], unique=True)

    op.create_table(
        "tenant_memberships",
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("role", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('dono', 'administrador', 'equipe')", name="ck_memberships_role"
        ),
    )
    op.create_index("ix_tenant_memberships_user_id", "tenant_memberships", ["user_id"])

    op.add_column(
        "user_sessions",
        sa.Column(
            "active_tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    # --- RLS: vínculos (lê os próprios em qualquer empresa; escreve só na ativa)
    op.execute("ALTER TABLE tenant_memberships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_memberships FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY vinculos_ler ON tenant_memberships FOR SELECT "
        "USING (tenant_id = app_tenant_id() OR user_id = app_user_id())"
    )
    for cmd in ("INSERT", "UPDATE", "DELETE"):
        clauses = {
            "INSERT": "WITH CHECK (tenant_id = app_tenant_id())",
            "UPDATE": (
                "USING (tenant_id = app_tenant_id()) WITH CHECK (tenant_id = app_tenant_id())"
            ),
            "DELETE": "USING (tenant_id = app_tenant_id())",
        }[cmd]
        op.execute(
            f"CREATE POLICY vinculos_{cmd.lower()} ON tenant_memberships FOR {cmd} {clauses}"
        )

    # --- RLS: empresas (lê a ativa e as que tem vínculo; altera só a ativa; nunca apaga)
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY empresas_ler ON tenants FOR SELECT USING ("
        "id = app_tenant_id() OR id IN "
        "(SELECT tenant_id FROM tenant_memberships WHERE user_id = app_user_id()))"
    )
    op.execute(
        "CREATE POLICY empresas_criar ON tenants FOR INSERT WITH CHECK (id = app_tenant_id())"
    )
    op.execute(
        "CREATE POLICY empresas_alterar ON tenants FOR UPDATE "
        "USING (id = app_tenant_id()) WITH CHECK (id = app_tenant_id())"
    )

    # --- Papel da aplicação: sem login até o provisionamento definir senha (ADR-0016 §1).
    op.execute(
        f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') "
        f"THEN CREATE ROLE {APP_ROLE} NOLOGIN; END IF; END $$"
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
    )
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION app_tenant_id(), app_user_id() TO {APP_ROLE}")
    op.execute(f"REVOKE ALL ON alembic_version FROM {APP_ROLE}")


def downgrade() -> None:
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "  # noqa: S608 (nome de papel fixo)
        f"REVOKE USAGE, SELECT ON SEQUENCES FROM {APP_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {APP_ROLE}"
    )
    op.drop_column("user_sessions", "active_tenant_id")
    op.drop_table("tenant_memberships")
    op.drop_table("tenants")
    op.execute("DROP FUNCTION app_user_id()")
    op.execute("DROP FUNCTION app_tenant_id()")
