"""cartão de crédito pelo provedor de pagamento (PAY-002, ADR-0029)

Só acrescenta: chave pública da conta conectada; parcelas, bandeira e motivo da recusa na
cobrança; forma `cartao_credito` liberada. Nada é apagado nem transformado.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REASONS = (
    "'saldo_insuficiente', 'dados_incorretos', 'autorizar_com_banco', 'cartao_bloqueado', "
    "'recusado_por_seguranca', 'pagamento_duplicado', 'muitas_tentativas', 'recusado'"
)


def upgrade() -> None:
    op.add_column("payment_accounts", sa.Column("public_key", sa.String(100)))
    op.add_column("payments", sa.Column("installments", sa.SmallInteger()))
    op.add_column("payments", sa.Column("card_brand", sa.String(30)))
    op.add_column("payments", sa.Column("failure_reason", sa.String(30)))
    op.drop_constraint("ck_payments_method", "payments", type_="check")
    op.create_check_constraint(
        "ck_payments_method", "payments", "method IN ('pix', 'cartao_credito')"
    )
    # Cartão sempre com bandeira e parcelas (1 a 12); Pix nunca.
    op.create_check_constraint(
        "ck_payments_cartao",
        "payments",
        "(method = 'cartao_credito') = (card_brand IS NOT NULL AND installments IS NOT NULL) "
        "AND (installments IS NULL OR installments BETWEEN 1 AND 12)",
    )
    op.create_check_constraint(
        "ck_payments_motivo",
        "payments",
        f"failure_reason IS NULL OR (status = 'falhou' AND failure_reason IN ({REASONS}))",
    )


def downgrade() -> None:
    # Falha de propósito se já houver cobrança com cartão: cobrança não se apaga (regra 9).
    op.drop_constraint("ck_payments_motivo", "payments", type_="check")
    op.drop_constraint("ck_payments_cartao", "payments", type_="check")
    op.drop_constraint("ck_payments_method", "payments", type_="check")
    op.create_check_constraint("ck_payments_method", "payments", "method IN ('pix')")
    op.drop_column("payments", "failure_reason")
    op.drop_column("payments", "card_brand")
    op.drop_column("payments", "installments")
    op.drop_column("payment_accounts", "public_key")
