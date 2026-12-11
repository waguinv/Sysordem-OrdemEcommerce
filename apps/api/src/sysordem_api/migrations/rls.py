"""Padrões de RLS para migrações (ADR-0016). Use em TODA tabela nova com tenant_id."""

from alembic import op

APP_ROLE = "sysordem_app"


def enable_tenant_isolation(table: str) -> None:
    """Liga RLS (inclusive para o dono) e restringe leitura e escrita à empresa ativa."""
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY isolamento_empresa ON {table} FOR ALL "
        "USING (tenant_id = app_tenant_id()) WITH CHECK (tenant_id = app_tenant_id())"
    )


def disable_tenant_isolation(table: str) -> None:
    op.execute(f"DROP POLICY IF EXISTS isolamento_empresa ON {table}")
    op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
