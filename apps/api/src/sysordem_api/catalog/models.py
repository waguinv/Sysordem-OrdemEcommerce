"""Tabelas do catálogo (ADR-0018). Todas com tenant_id e RLS (migração 0004).

Chaves estrangeiras compostas (tenant_id, id): a checagem de FK do Postgres ignora o RLS,
então só a FK composta garante que uma variante não aponte para valor de outra empresa.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from sysordem_api.db import Base, utcnow


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("tenants.id"))


class Attribute(Base):
    __tablename__ = "catalog_attributes"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_catalog_attributes_tenant_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AttributeValue(Base):
    __tablename__ = "catalog_attribute_values"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_catalog_attribute_values_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "attribute_id"],
            ["catalog_attributes.tenant_id", "catalog_attributes.id"],
            name="fk_catalog_attribute_values_attribute",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    attribute_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    value: Mapped[str] = mapped_column(String(40))
    swatch: Mapped[str | None] = mapped_column(String(7))
    position: Mapped[int] = mapped_column(Integer)


class Category(Base):
    __tablename__ = "catalog_categories"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_catalog_categories_tenant_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_products_code"),
        ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["catalog_categories.tenant_id", "catalog_categories.id"],
            name="fk_products_category",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    code: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(2000))
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    unit: Mapped[str] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProductAttribute(Base):
    """Atributos da grade do produto, na ordem em que aparecem."""

    __tablename__ = "product_attributes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_product_attributes_product",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "attribute_id"],
            ["catalog_attributes.tenant_id", "catalog_attributes.id"],
            name="fk_product_attributes_attribute",
        ),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    attribute_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    position: Mapped[int] = mapped_column(Integer)


class Variant(Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_product_variants_tenant_id"),
        UniqueConstraint("product_id", "option_key", name="uq_product_variants_combinacao"),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_product_variants_product",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    sku: Mapped[str] = mapped_column(String(40))
    barcode: Mapped[str | None] = mapped_column(String(14))
    # CAT-002 (ADR-0026): EAN-13 com prefixo 20, sequência da empresa; o banco impede mudar.
    internal_code: Mapped[str] = mapped_column(String(13))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    status: Mapped[str] = mapped_column(String(10))
    # Ids dos valores da combinação, ordenados: impede a mesma combinação duas vezes.
    option_key: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VariantValue(Base):
    __tablename__ = "product_variant_values"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_product_variant_values_variant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "value_id"],
            ["catalog_attribute_values.tenant_id", "catalog_attribute_values.id"],
            name="fk_product_variant_values_value",
        ),
    )

    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    value_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()


class CatalogCounter(Base):
    """Último número de código interno usado pela empresa (ADR-0026). Só cresce."""

    __tablename__ = "catalog_counters"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    last_internal_code: Mapped[int] = mapped_column(BigInteger)
