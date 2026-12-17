"""código secreto da página do pedido da loja (WEB-002, ADR-0045)

Só acrescenta: a coluna com o hash do código (vazia nos pedidos que já existem) e o índice único.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("public_token_hash", sa.String(64), nullable=True))
    op.create_index("ix_orders_public_token", "orders", ["public_token_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_orders_public_token", table_name="orders")
    op.drop_column("orders", "public_token_hash")
