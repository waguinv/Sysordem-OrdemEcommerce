"""Regras de clientes e fornecedores (ADR-0021).

Dado pessoal: a auditoria guarda só os nomes dos campos alterados, nunca os valores; o CPF sai
mascarado para quem não tem `clientes.documento`. Anonimizar apaga os dados pessoais e mantém
o id para os pedidos.
"""

import uuid
from collections.abc import Awaitable, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Select, delete, func, literal, or_, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.catalog.listing import decode_cursor, encode_cursor, like_pattern
from sysordem_api.db import utcnow
from sysordem_api.orders.models import Order
from sysordem_api.parties.documents import (
    cnpj_valido,
    cpf_valido,
    mask_cpf,
    normalize_document,
)
from sysordem_api.parties.models import Customer, CustomerAddress, Supplier
from sysordem_api.parties.schemas import (
    AddressIn,
    AddressOut,
    CustomerCreate,
    CustomerOut,
    CustomerPage,
    CustomerSummary,
    CustomerUpdate,
    SupplierCreate,
    SupplierOut,
    SupplierPage,
    SupplierSummary,
    SupplierUpdate,
)
from sysordem_api.pricing.models import KIND_PERSONALIZADA, PriceList

ANONYMIZED_NAME = "Cliente anonimizado"
# Pedidos que ainda usam o endereço do cliente: a anonimização espera (ADR-0022).
ORDERS_IN_PROGRESS = (
    "aguardando_pagamento",
    "confirmado",
    "em_separacao",
    "embalado",
    "despachado",
)


class PartyError(Exception):
    """Regra violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str, details: Any | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


def _constraint(e: IntegrityError) -> str | None:
    return getattr(getattr(e.orig, "diag", None), "constraint_name", None)


def _invalid(field: str, kind: str) -> PartyError:
    """Mesmo formato do 422 de validação: local e tipo, sem o valor enviado."""
    return PartyError("dados_invalidos", [{"loc": ["body", field], "type": kind}])


def _check_document(kind: str, document: str | None) -> None:
    if document is None:
        return
    ok = cpf_valido(document) if kind == "pf" else cnpj_valido(document)
    if not ok:
        raise _invalid("document", "documento_invalido")


def _document_out(kind: str, document: str | None, show: bool) -> tuple[str | None, bool]:
    if document is None or kind == "pj" or show:
        return document, False
    return mask_cpf(document), True


async def _price_list(
    db: AsyncSession, tenant_id: uuid.UUID, list_id: uuid.UUID | None
) -> uuid.UUID | None:
    if list_id is None:
        return None
    found = await db.scalar(
        select(PriceList.id).where(
            PriceList.tenant_id == tenant_id,
            PriceList.id == list_id,
            PriceList.kind == KIND_PERSONALIZADA,
            PriceList.status == "ativa",
        )
    )
    if found is None:
        raise PartyError("lista_nao_encontrada")
    return found


async def _document_taken(
    db: AsyncSession,
    model: type[Customer] | type[Supplier],
    tenant_id: uuid.UUID,
    document: str | None,
    exclude: uuid.UUID | None = None,
) -> None:
    if document is None:
        return
    query = select(model.id).where(model.tenant_id == tenant_id, model.document == document)
    if exclude is not None:
        query = query.where(model.id != exclude)
    found = await db.scalar(query)
    if found is not None:
        raise PartyError("documento_ja_cadastrado", {"id": str(found)})


async def _save(
    db: AsyncSession, model: type[Customer] | type[Supplier], write: Awaitable[None]
) -> None:
    """Grava e faz commit. A corrida de documento repetido pode estourar em qualquer flush
    (inclusive o automático antes de um DELETE), não só no commit: vira
    `documento_ja_cadastrado`."""
    try:
        await write
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        if _constraint(e) == f"uq_{model.__tablename__}_documento":
            raise PartyError("documento_ja_cadastrado") from None
        raise


def _search(
    query: Select[Any], model: type[Customer] | type[Supplier], q: str | None
) -> Select[Any]:
    if not q or not q.strip():
        return query
    term = q.strip()
    pattern = like_pattern(term)
    conds: list[ColumnElement[bool]] = [
        model.name.ilike(pattern, escape="\\"),
        model.trade_name.ilike(pattern, escape="\\"),
        model.email.ilike(pattern, escape="\\"),
    ]
    digits = "".join(c for c in term if c.isdigit())
    if len(digits) >= 4:
        conds.append(model.phone.like(f"%{digits}%"))
    doc = normalize_document(term)
    if cpf_valido(doc) or cnpj_valido(doc):
        conds.append(model.document == doc)
    return query.where(or_(*conds))


def _page_after(
    query: Select[Any], model: type[Customer] | type[Supplier], cursor: str | None
) -> Select[Any]:
    if not cursor:
        return query
    values = decode_cursor(cursor, 2)
    if values is None:
        raise PartyError("cursor_invalido")
    try:
        name, after_id = str(values[0]), uuid.UUID(str(values[1]))
    except (ValueError, TypeError):
        raise PartyError("cursor_invalido") from None
    return query.where(
        tuple_(func.lower(model.name), model.id) > tuple_(literal(name), literal(after_id))
    )


def _next_cursor(rows: Sequence[Customer] | Sequence[Supplier], limit: int) -> str | None:
    if len(rows) <= limit:
        return None
    last = rows[limit - 1]
    return encode_cursor([last.name.lower(), str(last.id)])


def _changed(row: object, values: dict[str, Any]) -> list[str]:
    """Aplica e devolve os nomes dos campos que mudaram (a auditoria não leva valores)."""
    changed = []
    for field, new in values.items():
        if getattr(row, field) != new:
            setattr(row, field, new)
            changed.append(field)
    return changed


# ---------- clientes ----------


async def _addresses(db: AsyncSession, customer_id: uuid.UUID) -> list[AddressOut]:
    rows = (
        await db.scalars(
            select(CustomerAddress)
            .where(CustomerAddress.customer_id == customer_id)
            .order_by(CustomerAddress.is_default.desc(), CustomerAddress.position)
        )
    ).all()
    return [
        AddressOut(
            id=a.id,
            label=a.label,
            zip_code=a.zip_code,
            street=a.street,
            number=a.number,
            complement=a.complement,
            district=a.district,
            city=a.city,
            state=a.state,  # type: ignore[arg-type]
            is_default=a.is_default,
        )
        for a in rows
    ]


async def _set_addresses(
    db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID, items: list[AddressIn]
) -> None:
    """Substitui a lista. Apaga antes de inserir: o índice de principal único não é adiado."""
    await db.execute(delete(CustomerAddress).where(CustomerAddress.customer_id == customer_id))
    has_default = any(a.is_default for a in items)
    for pos, a in enumerate(items):
        db.add(
            CustomerAddress(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                customer_id=customer_id,
                position=pos,
                label=a.label,
                zip_code=a.zip_code,
                street=a.street,
                number=a.number,
                complement=a.complement,
                district=a.district,
                city=a.city,
                state=a.state,
                is_default=a.is_default or (not has_default and pos == 0),
            )
        )


async def _customer(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> Customer:
    found = await db.scalar(
        select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
    )
    if found is None:
        raise PartyError("cliente_nao_encontrado")
    return found


async def get_customer(
    db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID, *, show_document: bool
) -> CustomerOut:
    c = await _customer(db, tenant_id, customer_id)
    document, masked = _document_out(c.kind, c.document, show_document)
    return CustomerOut(
        id=c.id,
        kind=c.kind,  # type: ignore[arg-type]
        name=c.name,
        trade_name=c.trade_name,
        document=document,
        document_masked=masked,
        email=c.email,
        phone=c.phone,
        phone_is_whatsapp=c.phone_is_whatsapp,
        notes=c.notes,
        accepts_marketing=c.accepts_marketing,
        marketing_consent_at=c.marketing_consent_at,
        price_list_id=c.price_list_id,
        status=c.status,  # type: ignore[arg-type]
        anonymized_at=c.anonymized_at,
        addresses=await _addresses(db, c.id),
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


async def list_customers(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    q: str | None,
    status: str | None,
    limit: int,
    cursor: str | None,
    show_document: bool,
) -> CustomerPage:
    query = (
        select(Customer)
        .where(Customer.tenant_id == tenant_id, Customer.anonymized_at.is_(None))
        .order_by(func.lower(Customer.name), Customer.id)
        .limit(limit + 1)
    )
    if status is not None:
        query = query.where(Customer.status == status)
    query = _page_after(_search(query, Customer, q), Customer, cursor)
    rows = (await db.scalars(query)).all()
    items = []
    for c in rows[:limit]:
        document, masked = _document_out(c.kind, c.document, show_document)
        items.append(
            CustomerSummary(
                id=c.id,
                kind=c.kind,  # type: ignore[arg-type]
                name=c.name,
                trade_name=c.trade_name,
                document=document,
                document_masked=masked,
                email=c.email,
                phone=c.phone,
                price_list_id=c.price_list_id,
                status=c.status,  # type: ignore[arg-type]
            )
        )
    return CustomerPage(items=items, next_cursor=_next_cursor(rows, limit))


async def create_customer(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    body: CustomerCreate,
    *,
    show_document: bool,
) -> CustomerOut:
    price_list_id = await _price_list(db, tenant_id, body.price_list_id)
    await _document_taken(db, Customer, tenant_id, body.document)
    now = utcnow()
    c = Customer(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        kind=body.kind,
        name=body.name,
        trade_name=body.trade_name,
        document=body.document,
        email=body.email,
        phone=body.phone,
        phone_is_whatsapp=body.phone_is_whatsapp,
        notes=body.notes,
        accepts_marketing=body.accepts_marketing,
        marketing_consent_at=now if body.accepts_marketing else None,
        price_list_id=price_list_id,
        status="ativo",
        anonymized_at=None,
        created_at=now,
        updated_at=now,
    )

    async def write() -> None:
        db.add(c)
        await db.flush()  # o endereço aponta para o cliente
        await _set_addresses(db, tenant_id, c.id, body.addresses)
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.CLIENTE_CRIADO,
            entity_type="cliente",
            entity_id=c.id,
            changes={"campos": sorted(body.model_fields_set | {"name"})},
        )

    await _save(db, Customer, write())
    return await get_customer(db, tenant_id, c.id, show_document=show_document)


async def update_customer(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    customer_id: uuid.UUID,
    body: CustomerUpdate,
    *,
    can_document: bool,
) -> CustomerOut:
    c = await _customer(db, tenant_id, customer_id)
    if c.anonymized_at is not None:
        raise PartyError("cliente_anonimizado")
    sent = body.model_fields_set
    values: dict[str, Any] = {
        f: getattr(body, f)
        for f in (
            "name",
            "trade_name",
            "document",
            "email",
            "phone",
            "phone_is_whatsapp",
            "notes",
            "accepts_marketing",
            "price_list_id",
            "status",
        )
        if f in sent
    }
    if "document" in values:
        new = values["document"]
        if c.document is not None and new != c.document and not can_document:
            raise PartyError("sem_permissao")
        _check_document(c.kind, new)
        await _document_taken(db, Customer, tenant_id, new, exclude=c.id)
    if values.get("trade_name") and c.kind == "pf":
        raise _invalid("trade_name", "nome_fantasia_so_pj")
    if "price_list_id" in values:
        values["price_list_id"] = await _price_list(db, tenant_id, values["price_list_id"])
    now = utcnow()

    async def write() -> None:
        changed = _changed(c, values)
        if "accepts_marketing" in changed:
            c.marketing_consent_at = now
        if body.addresses is not None:
            await _set_addresses(db, tenant_id, c.id, body.addresses)
            changed.append("addresses")
        if changed:
            c.updated_at = now
            record(
                db,
                tenant_id=tenant_id,
                actor=actor,
                action=AuditAction.CLIENTE_ALTERADO,
                entity_type="cliente",
                entity_id=c.id,
                changes={"campos": sorted(changed)},
            )

    await _save(db, Customer, write())
    return await get_customer(db, tenant_id, c.id, show_document=can_document)


async def anonymize_customer(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, customer_id: uuid.UUID, reason: str
) -> CustomerOut:
    c = await db.scalar(
        select(Customer)
        .where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
        .with_for_update()
    )
    if c is None:
        raise PartyError("cliente_nao_encontrado")
    if c.anonymized_at is not None:
        raise PartyError("cliente_anonimizado")
    busy = await db.scalar(
        select(func.count()).where(
            Order.tenant_id == tenant_id,
            Order.customer_id == c.id,
            Order.status.in_(ORDERS_IN_PROGRESS),
        )
    )
    if busy:
        raise PartyError("cliente_com_pedido_em_andamento", {"orders": busy})
    now = utcnow()
    _changed(
        c,
        {
            "name": ANONYMIZED_NAME,
            "trade_name": None,
            "document": None,
            "email": None,
            "phone": None,
            "phone_is_whatsapp": False,
            "notes": None,
            "accepts_marketing": False,
            "price_list_id": None,
            "status": "inativo",
        },
    )
    c.marketing_consent_at = now
    c.anonymized_at = now
    c.updated_at = now
    await db.execute(delete(CustomerAddress).where(CustomerAddress.customer_id == c.id))
    # Pedidos guardam valores e itens; a cópia pessoal sai junto (ADR-0022, a validar).
    await db.execute(
        update(Order)
        .where(Order.tenant_id == tenant_id, Order.customer_id == c.id)
        .values(
            customer_id=None,
            customer_name=ANONYMIZED_NAME,
            customer_kind=None,
            customer_document=None,
            customer_phone=None,
            customer_email=None,
            ship_label=None,
            ship_zip_code=None,
            ship_street=None,
            ship_number=None,
            ship_complement=None,
            ship_district=None,
            ship_city=None,
            ship_state=None,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.CLIENTE_ANONIMIZADO,
        entity_type="cliente",
        entity_id=c.id,
        reason=reason,
    )
    await db.commit()
    return await get_customer(db, tenant_id, c.id, show_document=True)


async def customer_price_list(
    db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> uuid.UUID | None:
    """Lista ativa do cliente, para o cálculo de preço. Anonimizado não existe para venda."""
    row = (
        await db.execute(
            select(Customer.id, PriceList.id)
            .outerjoin(
                PriceList,
                (PriceList.id == Customer.price_list_id)
                & (PriceList.kind == KIND_PERSONALIZADA)
                & (PriceList.status == "ativa"),
            )
            .where(
                Customer.tenant_id == tenant_id,
                Customer.id == customer_id,
                Customer.anonymized_at.is_(None),
            )
        )
    ).first()
    if row is None:
        raise PartyError("cliente_nao_encontrado")
    list_id: uuid.UUID | None = row[1]
    return list_id


# ---------- fornecedores ----------


def _supplier_out(s: Supplier) -> SupplierOut:
    return SupplierOut(
        id=s.id,
        kind=s.kind,  # type: ignore[arg-type]
        name=s.name,
        trade_name=s.trade_name,
        document=s.document,
        contact_name=s.contact_name,
        email=s.email,
        phone=s.phone,
        notes=s.notes,
        status=s.status,  # type: ignore[arg-type]
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


async def _supplier(db: AsyncSession, tenant_id: uuid.UUID, supplier_id: uuid.UUID) -> Supplier:
    found = await db.scalar(
        select(Supplier).where(Supplier.tenant_id == tenant_id, Supplier.id == supplier_id)
    )
    if found is None:
        raise PartyError("fornecedor_nao_encontrado")
    return found


async def get_supplier(
    db: AsyncSession, tenant_id: uuid.UUID, supplier_id: uuid.UUID
) -> SupplierOut:
    return _supplier_out(await _supplier(db, tenant_id, supplier_id))


async def list_suppliers(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    q: str | None,
    status: str | None,
    limit: int,
    cursor: str | None,
) -> SupplierPage:
    query = (
        select(Supplier)
        .where(Supplier.tenant_id == tenant_id)
        .order_by(func.lower(Supplier.name), Supplier.id)
        .limit(limit + 1)
    )
    if status is not None:
        query = query.where(Supplier.status == status)
    query = _page_after(_search(query, Supplier, q), Supplier, cursor)
    rows = (await db.scalars(query)).all()
    items = [
        SupplierSummary(
            id=s.id,
            kind=s.kind,  # type: ignore[arg-type]
            name=s.name,
            trade_name=s.trade_name,
            document=s.document,
            phone=s.phone,
            status=s.status,  # type: ignore[arg-type]
        )
        for s in rows[:limit]
    ]
    return SupplierPage(items=items, next_cursor=_next_cursor(rows, limit))


async def create_supplier(
    db: AsyncSession, tenant_id: uuid.UUID, actor: Actor, body: SupplierCreate
) -> SupplierOut:
    await _document_taken(db, Supplier, tenant_id, body.document)
    now = utcnow()
    s = Supplier(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        kind=body.kind,
        name=body.name,
        trade_name=body.trade_name,
        document=body.document,
        contact_name=body.contact_name,
        email=body.email,
        phone=body.phone,
        notes=body.notes,
        status="ativo",
        created_at=now,
        updated_at=now,
    )

    async def write() -> None:
        db.add(s)
        record(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action=AuditAction.FORNECEDOR_CRIADO,
            entity_type="fornecedor",
            entity_id=s.id,
            changes={"campos": sorted(body.model_fields_set | {"name"})},
        )

    await _save(db, Supplier, write())
    return await get_supplier(db, tenant_id, s.id)


async def update_supplier(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    supplier_id: uuid.UUID,
    body: SupplierUpdate,
) -> SupplierOut:
    s = await _supplier(db, tenant_id, supplier_id)
    values = {f: getattr(body, f) for f in body.model_fields_set}
    if "document" in values:
        _check_document(s.kind, values["document"])
        await _document_taken(db, Supplier, tenant_id, values["document"], exclude=s.id)

    async def write() -> None:
        changed = _changed(s, values)
        if changed:
            s.updated_at = utcnow()
            record(
                db,
                tenant_id=tenant_id,
                actor=actor,
                action=AuditAction.FORNECEDOR_ALTERADO,
                entity_type="fornecedor",
                entity_id=s.id,
                changes={"campos": sorted(changed)},
            )

    await _save(db, Supplier, write())
    return await get_supplier(db, tenant_id, s.id)
