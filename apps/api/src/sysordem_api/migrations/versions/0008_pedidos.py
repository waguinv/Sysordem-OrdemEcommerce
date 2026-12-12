"""pedidos, itens, histórico e configuração (ORD-001, ADR-0022)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from sysordem_api.migrations.rls import disable_tenant_isolation, enable_tenant_isolation

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("order_settings", "orders", "order_items", "order_events")
STATUSES = (
    "'rascunho', 'aguardando_pagamento', 'confirmado', 'em_separacao', 'embalado', "
    "'despachado', 'entregue', 'cancelado'"
)
# Estados com preço travado: total, subtotal e cópia dos itens obrigatórios.
CLOSED = "status <> 'rascunho' AND NOT (status = 'cancelado' AND subtotal IS NULL)"


def upgrade() -> None:
    op.create_table(
        "order_settings",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("team_discount_limit", sa.Numeric(5, 2), nullable=False),
        sa.Column("pending_minutes_online", sa.Integer(), nullable=False),
        sa.Column("pending_minutes_manual", sa.Integer(), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "team_discount_limit BETWEEN 0 AND 100", name="ck_order_settings_desconto"
        ),
        sa.CheckConstraint(
            "pending_minutes_online BETWEEN 5 AND 10080 "
            "AND pending_minutes_manual BETWEEN 5 AND 10080",
            name="ck_order_settings_prazo",
        ),
        sa.CheckConstraint("last_number >= 0", name="ck_order_settings_numero"),
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("channel", sa.String(15), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("customer_name", sa.String(120), nullable=True),
        sa.Column("customer_kind", sa.String(2), nullable=True),
        sa.Column("customer_document", sa.String(14), nullable=True),
        sa.Column("customer_phone", sa.String(11), nullable=True),
        sa.Column("customer_email", sa.String(320), nullable=True),
        sa.Column("delivery_method", sa.String(10), nullable=False),
        sa.Column("ship_label", sa.String(30), nullable=True),
        sa.Column("ship_zip_code", sa.String(8), nullable=True),
        sa.Column("ship_street", sa.String(120), nullable=True),
        sa.Column("ship_number", sa.String(10), nullable=True),
        sa.Column("ship_complement", sa.String(60), nullable=True),
        sa.Column("ship_district", sa.String(60), nullable=True),
        sa.Column("ship_city", sa.String(60), nullable=True),
        sa.Column("ship_state", sa.String(2), nullable=True),
        sa.Column("discount_type", sa.String(10), nullable=True),
        sa.Column("discount_value", sa.Numeric(12, 2), nullable=True),
        sa.Column("discount_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("shipping_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("subtotal", sa.Numeric(12, 2), nullable=True),
        sa.Column("total", sa.Numeric(12, 2), nullable=True),
        sa.Column("wholesale", JSONB(), nullable=True),
        sa.Column("payment_method", sa.String(20), nullable=True),
        sa.Column("payment_note", sa.String(200), nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("reservation_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_orders_tenant_id"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_orders_number"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_orders_idempotencia"),
        sa.UniqueConstraint("tenant_id", "reservation_id", name="uq_orders_reserva"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_orders_customer",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reservation_id"],
            ["stock_reservations.tenant_id", "stock_reservations.id"],
            name="fk_orders_reservation",
        ),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_orders_status"),
        sa.CheckConstraint(
            "channel IN ('balcao', 'whatsapp', 'manual', 'loja', 'marketplace', 'api')",
            name="ck_orders_canal",
        ),
        sa.CheckConstraint("number > 0", name="ck_orders_numero"),
        sa.CheckConstraint(
            "(delivery_method = 'retirada' AND ship_zip_code IS NULL) OR "
            "(delivery_method = 'entrega' AND (ship_zip_code ~ '^[0-9]{8}$' OR "
            "customer_name = 'Cliente anonimizado'))",
            name="ck_orders_entrega",
        ),
        sa.CheckConstraint(
            "(discount_type IS NULL AND discount_value IS NULL) OR "
            "(discount_type = 'percent' AND discount_value > 0 AND discount_value <= 100) OR "
            "(discount_type = 'amount' AND discount_value > 0)",
            name="ck_orders_desconto",
        ),
        sa.CheckConstraint(
            "shipping_amount >= 0 AND (subtotal IS NULL OR subtotal >= 0) "
            "AND (discount_amount IS NULL OR "
            "(discount_amount >= 0 AND discount_amount <= subtotal)) "
            "AND (total IS NULL OR "
            "total = subtotal - coalesce(discount_amount, 0) + shipping_amount)",
            name="ck_orders_valores",
        ),
        sa.CheckConstraint(
            f"NOT ({CLOSED}) OR (subtotal IS NOT NULL AND total IS NOT NULL "
            "AND reservation_id IS NOT NULL)",
            name="ck_orders_fechado",
        ),
        sa.CheckConstraint(
            "status <> 'aguardando_pagamento' OR expires_at IS NOT NULL",
            name="ck_orders_prazo",
        ),
        sa.CheckConstraint(
            "status NOT IN ('confirmado', 'em_separacao', 'embalado', 'despachado', 'entregue') "
            "OR payment_method IS NOT NULL",
            name="ck_orders_pagamento",
        ),
    )
    op.create_index("ix_orders_recentes", "orders", ["tenant_id", "created_at", "id"])
    op.create_index("ix_orders_cliente", "orders", ["tenant_id", "customer_id"])
    # Vencimento: só os que aguardam pagamento.
    op.execute(
        "CREATE INDEX ix_orders_vencimento ON orders (tenant_id, expires_at) "
        "WHERE status = 'aguardando_pagamento'"
    )

    op.create_table(
        "order_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("sku", sa.String(40), nullable=True),
        sa.Column("product_name", sa.String(120), nullable=True),
        sa.Column("options", sa.String(200), nullable=True),
        sa.Column("unit", sa.String(5), nullable=True),
        sa.Column("base_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("rule", sa.String(10), nullable=True),
        sa.Column("price_list_id", sa.Uuid(), nullable=True),
        sa.Column("total", sa.Numeric(12, 2), nullable=True),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=True),
        sa.UniqueConstraint("order_id", "variant_id", name="uq_order_items_variante"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_items_order",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_order_items_variant",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_order_items_quantidade"),
        # Cópia completa ou nenhuma (rascunho).
        sa.CheckConstraint(
            "(sku IS NULL) = (unit_price IS NULL) AND (sku IS NULL) = (total IS NULL) "
            "AND (sku IS NULL) = (rule IS NULL) AND (unit_price IS NULL OR unit_price >= 0)",
            name="ck_order_items_copia",
        ),
        sa.CheckConstraint(
            "rule IS NULL OR rule IN ('varejo', 'atacado', 'lista')", name="ck_order_items_regra"
        ),
    )
    op.create_index("ix_order_items_order", "order_items", ["order_id", "position"])

    op.create_table(
        "order_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(25), nullable=True),
        sa.Column("to_status", sa.String(25), nullable=False),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["orders.tenant_id", "orders.id"],
            name="fk_order_events_order",
        ),
        sa.CheckConstraint(f"to_status IN ({STATUSES})", name="ck_order_events_status"),
    )
    op.create_index("ix_order_events_order", "order_events", ["order_id", "created_at"])

    for table in TABLES:
        enable_tenant_isolation(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_isolation(table)
        op.drop_table(table)
