"""código interno das variantes: EAN-13 prefixo 20 por empresa (CAT-002, ADR-0026)

Só acrescenta: a coluna nova é preenchida para as variantes que já existem; nada existente muda.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from sysordem_api.migrations.rls import APP_ROLE, disable_tenant_isolation, enable_tenant_isolation

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _code(sequence: int) -> str:
    # Cópia fixa da regra de sysordem_api.catalog.codes: migração não depende de código que muda.
    body = f"20{sequence:010d}"
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


def upgrade() -> None:
    op.create_table(
        "catalog_counters",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("last_internal_code", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "last_internal_code BETWEEN 0 AND 9999999999", name="ck_catalog_counters_faixa"
        ),
    )
    # O contador nunca volta: número usado não é reaproveitado, nem por engano do app.
    op.execute(
        """
        CREATE FUNCTION impede_contador_voltar() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.last_internal_code < OLD.last_internal_code THEN
                RAISE EXCEPTION 'o contador de código interno não pode voltar'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER tg_catalog_counters_so_cresce BEFORE UPDATE ON catalog_counters "
        "FOR EACH ROW EXECUTE FUNCTION impede_contador_voltar()"
    )
    op.execute(f"REVOKE DELETE, TRUNCATE ON catalog_counters FROM {APP_ROLE}")

    op.add_column("product_variants", sa.Column("internal_code", sa.String(13), nullable=True))

    # Preenche as variantes existentes. O RLS fica suspenso só para o dono, dentro desta
    # transação, para enxergar todas as empresas; volta a valer antes do fim.
    conn = op.get_bind()
    for table in ("products", "product_variants"):
        conn.execute(sa.text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
    rows = conn.execute(
        sa.text(
            "SELECT v.id, v.tenant_id FROM product_variants v "
            "JOIN products p ON p.id = v.product_id "
            "ORDER BY v.tenant_id, p.code, v.created_at, v.sku"
        )
    ).all()
    barcodes: dict[object, set[str]] = {}
    for tenant_id, barcode in conn.execute(
        sa.text("SELECT tenant_id, barcode FROM product_variants WHERE barcode IS NOT NULL")
    ):
        barcodes.setdefault(tenant_id, set()).add(barcode)
    last: dict[object, int] = {}
    for variant_id, tenant_id in rows:
        n = last.get(tenant_id, 0)
        while True:
            n += 1
            code = _code(n)
            if code not in barcodes.get(tenant_id, set()):
                break
        last[tenant_id] = n
        conn.execute(
            sa.text("UPDATE product_variants SET internal_code = :c WHERE id = :i"),
            {"c": code, "i": variant_id},
        )
    for tenant_id, n in last.items():
        conn.execute(
            sa.text("INSERT INTO catalog_counters (tenant_id, last_internal_code) VALUES (:t, :n)"),
            {"t": tenant_id, "n": n},
        )
    for table in ("products", "product_variants"):
        conn.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))

    op.alter_column("product_variants", "internal_code", nullable=False)
    op.create_index(
        "uq_product_variants_internal_code",
        "product_variants",
        ["tenant_id", "internal_code"],
        unique=True,
    )
    op.create_check_constraint(
        "ck_product_variants_internal_code",
        "product_variants",
        "internal_code ~ '^20[0-9]{11}$'",
    )
    # Código interno é estável: depois de gravado, não muda.
    op.execute(
        """
        CREATE FUNCTION impede_mudar_codigo_interno() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.internal_code IS DISTINCT FROM OLD.internal_code THEN
                RAISE EXCEPTION 'o código interno da variante não muda'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER tg_product_variants_codigo_fixo BEFORE UPDATE OF internal_code "
        "ON product_variants FOR EACH ROW EXECUTE FUNCTION impede_mudar_codigo_interno()"
    )

    enable_tenant_isolation("catalog_counters")


def downgrade() -> None:
    op.execute("DROP TRIGGER tg_product_variants_codigo_fixo ON product_variants")
    op.execute("DROP FUNCTION impede_mudar_codigo_interno()")
    op.drop_constraint("ck_product_variants_internal_code", "product_variants", type_="check")
    op.drop_index("uq_product_variants_internal_code", table_name="product_variants")
    op.drop_column("product_variants", "internal_code")
    disable_tenant_isolation("catalog_counters")
    op.drop_table("catalog_counters")
    op.execute("DROP FUNCTION impede_contador_voltar()")
