"""pagamentos: conta de recebimento por provedor, cobranças e avisos (PAY-001, ADR-0023)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    "'pendente', 'aprovado', 'cancelado', 'expirado', 'estorno_solicitado', 'estornado', 'falhou'"
)


def _origins(values: str) -> None:
    op.drop_constraint("ck_audit_log_origin", "audit_log", type_="check")
    op.create_check_constraint("ck_audit_log_origin", "audit_log", f"origin IN ({values})")


def upgrade() -> None:
    op.create_table(
        "payment_accounts",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("external_user_id", sa.String(40), nullable=False),
        sa.Column("account_label", sa.String(120)),
        sa.Column("live_mode", sa.Boolean(), nullable=False),
        sa.Column("key_id", sa.String(20), nullable=False),
        sa.Column("access_token_enc", sa.LargeBinary(), nullable=False),
        sa.Column("refresh_token_enc", sa.LargeBinary(), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("connected_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("provider IN ('mercadopago')", name="ck_payment_accounts_provider"),
        sa.CheckConstraint(
            "status IN ('conectada', 'expirada')", name="ck_payment_accounts_status"
        ),
    )

    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("account_ref", sa.String(40), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("provider_ref", sa.String(64), nullable=False),
        sa.Column("qr_code", sa.Text()),
        sa.Column("qr_code_base64", sa.Text()),
        sa.Column("ticket_url", sa.String(500)),
        sa.Column("live_mode", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("refunded_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"], ["orders.tenant_id", "orders.id"], name="fk_payments_order"
        ),
        sa.UniqueConstraint("provider", "provider_ref", name="uq_payments_provider_ref"),
        sa.CheckConstraint("provider IN ('mercadopago')", name="ck_payments_provider"),
        sa.CheckConstraint("method IN ('pix')", name="ck_payments_method"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_payments_status"),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount"),
        sa.CheckConstraint(
            "(status IN ('aprovado', 'estorno_solicitado', 'estornado')) = (paid_at IS NOT NULL)",
            name="ck_payments_pago",
        ),
        sa.CheckConstraint(
            "(status = 'estornado') = (refunded_at IS NOT NULL)", name="ck_payments_estornado"
        ),
    )
    op.create_index("ix_payments_order", "payments", ["tenant_id", "order_id", "created_at"])
    # Um Pix pendente por pedido: dois cliques não geram duas cobranças.
    op.create_index(
        "uq_payments_pendente",
        "payments",
        ["tenant_id", "order_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pendente'"),
    )

    op.create_table(
        "payment_webhook_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column("data_id", sa.String(100), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "request_id", name="uq_payment_webhook_events_request"),
    )

    for table in ("payment_accounts", "payments"):
        enable_tenant_isolation(table)
    # O webhook chega sem empresa: enxerga SÓ a cobrança cujo id do provedor ele informou
    # (app.provider_ref, gravado na transação), para descobrir a empresa. Só leitura.
    op.execute(
        "CREATE POLICY consulta_webhook ON payments FOR SELECT "
        "USING (provider_ref = NULLIF(current_setting('app.provider_ref', true), ''))"
    )
    _origins("'api', 'cli', 'worker', 'webhook'")


def downgrade() -> None:
    # Falha de propósito se já houver auditoria feita pelo webhook: auditoria não se apaga.
    _origins("'api', 'cli', 'worker'")
    op.execute("DROP POLICY consulta_webhook ON payments")
    for table in ("payments", "payment_accounts"):
        disable_tenant_isolation(table)
    op.drop_table("payment_webhook_events")
    op.drop_index("uq_payments_pendente", table_name="payments")
    op.drop_index("ix_payments_order", table_name="payments")
    op.drop_table("payments")
    op.drop_table("payment_accounts")
