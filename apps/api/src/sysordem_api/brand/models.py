"""Tabelas da marca (ADR-0025, migração 0011). Todas com RLS por empresa.

- `brand_assets`: imagens enviadas (o arquivo fica no armazenamento S3; aqui, medidas e hash).
- `brand_drafts`: o rascunho em edição, um por empresa.
- `brand_versions`: cada publicação, imutável, com as escolhas e os tokens calculados.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


class BrandAsset(Base):
    __tablename__ = "brand_assets"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_brand_assets_tenant_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    kind: Mapped[str] = mapped_column(String(20))
    storage_key: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))


def _asset_fk(col: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", col],
        ["brand_assets.tenant_id", "brand_assets.id"],
        name=f"fk_brand_drafts_{col}",
    )


class BrandDraft(Base):
    __tablename__ = "brand_drafts"
    __table_args__ = (
        _asset_fk("logo_light_id"),
        _asset_fk("logo_dark_id"),
        _asset_fk("logo_mono_id"),
        _asset_fk("icon_square_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(60))
    slogan: Mapped[str | None] = mapped_column(String(120))
    color_primary: Mapped[str] = mapped_column(String(7))
    color_secondary: Mapped[str] = mapped_column(String(7))
    color_background: Mapped[str] = mapped_column(String(7))
    font_family: Mapped[str] = mapped_column(String(20))
    radius: Mapped[str] = mapped_column(String(20))
    logo_light_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    logo_dark_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    logo_mono_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    icon_square_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))


class BrandVersion(Base):
    __tablename__ = "brand_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "version", name="uq_brand_versions_tenant_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    version: Mapped[int] = mapped_column(Integer)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    tokens: Mapped[dict[str, Any]] = mapped_column(JSONB)
    adjustments: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    restored_from: Mapped[int | None] = mapped_column(Integer)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
