"""rotinas do worker: leitura da lista de empresas (ADR-0024)

As rotinas do sistema rodam empresa por empresa, cada uma com o RLS normal. Para saber QUAIS
empresas existem, o worker liga `app.rotina_sistema` na transação e enxerga só a tabela
`tenants` (leitura). Nenhuma outra tabela ganha exceção.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE POLICY empresas_rotina ON tenants FOR SELECT "
        "USING (current_setting('app.rotina_sistema', true) = 'on')"
    )


def downgrade() -> None:
    op.execute("DROP POLICY empresas_rotina ON tenants")
