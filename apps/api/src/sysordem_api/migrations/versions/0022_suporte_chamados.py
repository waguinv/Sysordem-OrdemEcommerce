"""suporte padrão SysOrdem: chamados e eventos da Central (SUP-001, ADR-0037)

Só cria tabelas novas, com tenant_id e RLS. Nada existente muda.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("support_tickets", "support_central_events")


def upgrade() -> None:
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("requester_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        # Cópia do que vai para a Central, tirada na abertura: o worker não lê `users`.
        sa.Column("requester_name", sa.String(120), nullable=False),
        sa.Column("requester_email", sa.String(320), nullable=False),
        sa.Column("requester_role", sa.String(30), nullable=False),
        sa.Column("tenant_label", sa.String(200), nullable=False),
        sa.Column("screen_code", sa.String(30)),
        sa.Column("screen_name", sa.String(120), nullable=False),
        sa.Column("screen_path", sa.String(300)),
        sa.Column("app_version", sa.String(40), nullable=False),
        sa.Column("urgency", sa.String(10), nullable=False),
        sa.Column("did_what", sa.Text(), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("happened", sa.Text(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("central_ref", sa.String(40)),
        sa.Column("reply", sa.Text()),
        sa.Column("replied_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("central_event_at", sa.DateTime(timezone=True)),
        sa.Column("unread", sa.Boolean(), nullable=False),
        sa.Column("delivery", sa.String(10), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("last_error", sa.String(60)),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("urgency IN ('normal', 'urgente')", name="ck_support_tickets_urgencia"),
        sa.CheckConstraint(
            "status IN ('novo', 'em_analise', 'resolvido')", name="ck_support_tickets_status"
        ),
        sa.CheckConstraint(
            "(delivery = 'enviando' AND next_attempt_at IS NOT NULL AND sent_at IS NULL)"
            " OR (delivery = 'enviado' AND next_attempt_at IS NULL AND sent_at IS NOT NULL)"
            " OR (delivery = 'falhou' AND next_attempt_at IS NULL AND sent_at IS NULL)",
            name="ck_support_tickets_envio",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_support_tickets_tentativas"),
        sa.CheckConstraint("length(happened) BETWEEN 5 AND 4000", name="ck_support_tickets_relato"),
    )
    op.create_index("ix_support_tickets_tenant_seq", "support_tickets", ["tenant_id", "seq"])
    op.create_index(
        "ix_support_tickets_requester",
        "support_tickets",
        ["tenant_id", "requester_id", "created_at"],
    )
    op.create_index(
        "ix_support_tickets_enviando",
        "support_tickets",
        ["tenant_id", "next_attempt_at"],
        postgresql_where=sa.text("delivery = 'enviando'"),
    )
    op.create_table(
        "support_central_events",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("event_id", sa.String(100), primary_key=True),
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["ticket_id"], ["support_tickets.id"], name="fk_support_central_events_chamado"
        ),
    )
    for table in TABLES:
        enable_tenant_isolation(table)
    # O aviso da Central chega sem empresa: enxerga SÓ o chamado que ele informou
    # (app.support_ticket, gravado na transação), para descobrir a empresa. Só leitura.
    op.execute(
        "CREATE POLICY consulta_central ON support_tickets FOR SELECT "
        "USING (id::text = NULLIF(current_setting('app.support_ticket', true), ''))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY consulta_central ON support_tickets")
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
    op.drop_table("support_central_events")
    op.drop_index("ix_support_tickets_enviando", table_name="support_tickets")
    op.drop_index("ix_support_tickets_requester", table_name="support_tickets")
    op.drop_index("ix_support_tickets_tenant_seq", table_name="support_tickets")
    op.drop_table("support_tickets")
