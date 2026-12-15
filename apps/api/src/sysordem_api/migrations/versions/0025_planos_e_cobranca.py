"""planos, limites e cobrança pela Central (SUB-001, ADR-0040)

Só acrescenta. As empresas que já existem ficam no plano `padrao`, ACTIVE e sem prazo: nada
muda para elas. Os dois planos nascem sem limites e com todos os recursos, até o dono
configurar na Central. `plans` e `central_audit_log` são da plataforma (sem empresa): sem RLS,
como as tabelas de login. A auditoria das empresas ganha a origem `central`.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LIMITS = {"produtos": None, "usuarios": None, "pedidos_mes": None}
_FEATURES = ["pagamentos_online", "frete_integrado", "automacoes", "pdv", "atacado"]


def _origins(values: str) -> None:
    op.drop_constraint("ck_audit_log_origin", "audit_log", type_="check")
    op.create_check_constraint("ck_audit_log_origin", "audit_log", f"origin IN ({values})")


def upgrade() -> None:
    plans = op.create_table(
        "plans",
        sa.Column("code", sa.String(40), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("limits", JSONB(), nullable=False),
        sa.Column("features", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("code ~ '^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$'", name="ck_plans_code"),
    )
    op.bulk_insert(
        plans,
        [
            {"code": "teste", "name": "Teste grátis", "limits": _LIMITS, "features": _FEATURES},
            {"code": "padrao", "name": "Padrão", "limits": _LIMITS, "features": _FEATURES},
        ],
    )

    op.add_column(
        "tenants",
        sa.Column(
            "plan_code",
            sa.String(40),
            sa.ForeignKey("plans.code", name="fk_tenants_plan_code"),
            nullable=False,
            server_default="padrao",
        ),
    )
    op.add_column(
        "tenants", sa.Column("status", sa.String(10), nullable=False, server_default="ACTIVE")
    )
    op.add_column(
        "tenants", sa.Column("trial", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("tenants", sa.Column("access_until", sa.Date()))
    op.add_column(
        "tenants", sa.Column("grace_days", sa.Integer(), nullable=False, server_default="7")
    )
    op.add_column(
        "tenants",
        sa.Column("blocked_by_central", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("tenants", sa.Column("contract_ref", sa.String(60)))
    op.create_check_constraint("ck_tenants_status", "tenants", "status IN ('ACTIVE', 'SUSPENDED')")
    op.create_check_constraint("ck_tenants_grace_days", "tenants", "grace_days BETWEEN 0 AND 60")

    op.create_table(
        "central_audit_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operator_user", sa.String(60), nullable=False),
        sa.Column("operator_name", sa.String(120), nullable=False),
        sa.Column("operator_profile", sa.String(30), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("tenant_slug", sa.String(40)),
        sa.Column("changes", JSONB()),
        sa.Column("reason", sa.String(500)),
    )
    op.create_index("ix_central_audit_log_created_at", "central_audit_log", ["created_at"])
    _origins("'api', 'cli', 'worker', 'webhook', 'central'")


def downgrade() -> None:
    # A auditoria é imutável (0003): com registros da Central, descer apagaria história.
    feitos = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM audit_log WHERE origin = 'central'")
    )
    if feitos:
        raise RuntimeError("Há registros da Central na auditoria; a 0025 não pode ser desfeita.")
    _origins("'api', 'cli', 'worker', 'webhook'")
    op.drop_index("ix_central_audit_log_created_at", "central_audit_log")
    op.drop_table("central_audit_log")
    op.drop_constraint("ck_tenants_grace_days", "tenants", type_="check")
    op.drop_constraint("ck_tenants_status", "tenants", type_="check")
    for col in (
        "contract_ref",
        "blocked_by_central",
        "grace_days",
        "access_until",
        "trial",
        "status",
        "plan_code",
    ):
        op.drop_column("tenants", col)
    op.drop_table("plans")
