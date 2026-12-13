"""marca por empresa: imagens, rascunho e versões publicadas (BRD-001, ADR-0025)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from sysordem_api.migrations.rls import (
    APP_ROLE,
    disable_tenant_isolation,
    enable_tenant_isolation,
)

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "'logo_light', 'logo_dark', 'logo_mono', 'icon_square'"
HEX = "~ '^#[0-9a-f]{6}$'"
TABLES = ("brand_versions", "brand_drafts", "brand_assets")


def _asset_fk(col: str) -> sa.ForeignKeyConstraint:
    """FK composta: a checagem de FK ignora o RLS; esta garante a mesma empresa."""
    return sa.ForeignKeyConstraint(
        ["tenant_id", col],
        ["brand_assets.tenant_id", "brand_assets.id"],
        name=f"fk_brand_drafts_{col}",
    )


def upgrade() -> None:
    op.create_table(
        "brand_assets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("storage_key", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(20), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_brand_assets_tenant_id"),
        sa.CheckConstraint(f"kind IN ({KINDS})", name="ck_brand_assets_kind"),
        sa.CheckConstraint(
            "content_type IN ('image/png', 'image/jpeg', 'image/webp')",
            name="ck_brand_assets_content_type",
        ),
        sa.CheckConstraint(
            "size_bytes > 0 AND size_bytes <= 2097152", name="ck_brand_assets_tamanho"
        ),
        # A chave do arquivo sempre começa pela empresa dona dele.
        sa.CheckConstraint(
            "storage_key LIKE 'tenants/' || tenant_id::text || '/%'",
            name="ck_brand_assets_prefixo",
        ),
    )
    op.create_table(
        "brand_drafts",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("display_name", sa.String(60), nullable=False),
        sa.Column("slogan", sa.String(120)),
        sa.Column("color_primary", sa.String(7), nullable=False),
        sa.Column("color_secondary", sa.String(7), nullable=False),
        sa.Column("color_background", sa.String(7), nullable=False),
        sa.Column("font_family", sa.String(20), nullable=False),
        sa.Column("radius", sa.String(20), nullable=False),
        sa.Column("logo_light_id", sa.Uuid()),
        sa.Column("logo_dark_id", sa.Uuid()),
        sa.Column("logo_mono_id", sa.Uuid()),
        sa.Column("icon_square_id", sa.Uuid()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        _asset_fk("logo_light_id"),
        _asset_fk("logo_dark_id"),
        _asset_fk("logo_mono_id"),
        _asset_fk("icon_square_id"),
        sa.CheckConstraint(
            f"color_primary {HEX} AND color_secondary {HEX} AND color_background {HEX}",
            name="ck_brand_drafts_cores",
        ),
        sa.CheckConstraint(
            "radius IN ('reto', 'suave', 'arredondado')", name="ck_brand_drafts_radius"
        ),
    )
    op.create_table(
        "brand_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("settings", postgresql.JSONB(), nullable=False),
        sa.Column("tokens", postgresql.JSONB(), nullable=False),
        sa.Column("adjustments", postgresql.JSONB(), nullable=False),
        sa.Column("restored_from", sa.Integer()),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "version", name="uq_brand_versions_tenant_version"),
        sa.CheckConstraint("version >= 1", name="ck_brand_versions_numero"),
        sa.CheckConstraint(
            "restored_from IS NULL OR (restored_from >= 1 AND restored_from < version)",
            name="ck_brand_versions_restaurada",
        ),
    )
    for table in TABLES:
        enable_tenant_isolation(table)
    # Versão publicada é imutável e imagens não são apagadas (uma versão antiga pode usá-las):
    # o papel da API não altera nem apaga essas linhas.
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON brand_versions FROM {APP_ROLE}")
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON brand_assets FROM {APP_ROLE}")


def downgrade() -> None:
    for table in TABLES:
        disable_tenant_isolation(table)
        op.drop_table(table)
