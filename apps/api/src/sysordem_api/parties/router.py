"""Rotas de clientes e fornecedores (CUS-001, ADR-0021).

Permissões:
- `clientes.ver` / `clientes.editar` (todos os papéis);
- `clientes.documento` (dono e administrador) para ver o CPF inteiro e trocar um documento já
  cadastrado;
- `clientes.anonimizar` (só o dono);
- `fornecedores.ver` / `fornecedores.editar` (dono e administrador).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.parties import service
from sysordem_api.parties.schemas import (
    AnonymizeIn,
    CustomerCreate,
    CustomerOut,
    CustomerPage,
    CustomerUpdate,
    PartyStatus,
    SupplierCreate,
    SupplierOut,
    SupplierPage,
    SupplierUpdate,
)
from sysordem_api.tenants.deps import SEM_PERMISSAO, TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter()

VerCliente = Annotated[TenantContext, Depends(require_permission(Permission.CLIENTES_VER))]
EditarCliente = Annotated[TenantContext, Depends(require_permission(Permission.CLIENTES_EDITAR))]
Anonimizar = Annotated[TenantContext, Depends(require_permission(Permission.CLIENTES_ANONIMIZAR))]
VerFornecedor = Annotated[TenantContext, Depends(require_permission(Permission.FORNECEDORES_VER))]
EditarFornecedor = Annotated[
    TenantContext, Depends(require_permission(Permission.FORNECEDORES_EDITAR))
]

_ERRORS = {
    "cliente_nao_encontrado": (404, "Cliente não encontrado."),
    "fornecedor_nao_encontrado": (404, "Fornecedor não encontrado."),
    "lista_nao_encontrada": (404, "Lista de preço não encontrada ou desligada."),
    "documento_ja_cadastrado": (409, "Já existe um cadastro com esse documento."),
    "cliente_anonimizado": (409, "Este cliente foi anonimizado e não pode ser alterado."),
    "cliente_com_pedido_em_andamento": (
        409,
        "O cliente tem pedido em andamento: conclua ou cancele antes de anonimizar.",
    ),
    "dados_invalidos": (422, "Dados inválidos."),
    "cursor_invalido": (422, "Página inválida. Recarregue a lista."),
}


def _erro(e: service.PartyError) -> AppError:
    if e.code == "sem_permissao":
        return SEM_PERMISSAO
    status_code, message = _ERRORS[e.code]
    return AppError(status_code, e.code, message, e.details)


def _ve_documento(ctx: TenantContext) -> bool:
    return Permission.CLIENTES_DOCUMENTO in ctx.permissions


_CSRF = [Depends(require_csrf_header)]

Q = Annotated[
    str | None,
    Query(
        max_length=100,
        description=(
            "Busca em nome, nome fantasia e e-mail; com 4 dígitos ou mais, também no telefone; "
            "documento completo (com ou sem pontuação) acha o cadastro exato."
        ),
    ),
]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(max_length=500)]


# ---------- clientes ----------


@router.get(
    "/customers",
    tags=["clientes"],
    response_model=CustomerPage,
    responses=error_responses(401, 403, 409, 422),
    summary="Clientes, por nome",
    description=(
        "Exige `clientes.ver`. Por padrão só ativos; `status` filtra. Anonimizados não "
        "aparecem. 422 `cursor_invalido`."
    ),
)
async def listar_clientes(
    ctx: VerCliente,
    db: DbDep,
    q: Q = None,
    status: PartyStatus | None = "ativo",
    limit: Limit = 50,
    cursor: Cursor = None,
) -> CustomerPage:
    try:
        return await service.list_customers(
            db,
            ctx.tenant_id,
            q=q,
            status=status,
            limit=limit,
            cursor=cursor,
            show_document=_ve_documento(ctx),
        )
    except service.PartyError as e:
        raise _erro(e) from None


@router.post(
    "/customers",
    tags=["clientes"],
    response_model=CustomerOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Cadastrar cliente",
    description=(
        "Exige `clientes.editar`. Só o nome é obrigatório: no balcão, nome e WhatsApp bastam. "
        "Documento é único por empresa: 409 `documento_ja_cadastrado` com o `id` do cadastro "
        "existente em `details`. `price_list_id` precisa ser uma lista personalizada ativa: "
        "404 `lista_nao_encontrada`. O primeiro endereço vira o principal se nenhum for "
        "marcado."
    ),
)
async def criar_cliente(body: CustomerCreate, ctx: EditarCliente, db: DbDep) -> CustomerOut:
    try:
        return await service.create_customer(
            db, ctx.tenant_id, ctx.actor, body, show_document=_ve_documento(ctx)
        )
    except service.PartyError as e:
        raise _erro(e) from None


@router.get(
    "/customers/{customer_id}",
    tags=["clientes"],
    response_model=CustomerOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Cliente com endereços",
    description="Exige `clientes.ver`. 404 `cliente_nao_encontrado`.",
)
async def ver_cliente(customer_id: UUID, ctx: VerCliente, db: DbDep) -> CustomerOut:
    try:
        return await service.get_customer(
            db, ctx.tenant_id, customer_id, show_document=_ve_documento(ctx)
        )
    except service.PartyError as e:
        raise _erro(e) from None


@router.patch(
    "/customers/{customer_id}",
    tags=["clientes"],
    response_model=CustomerOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Alterar cliente",
    description=(
        "Exige `clientes.editar`. Só os campos enviados mudam; `addresses` substitui a lista. "
        "Trocar ou apagar um documento já cadastrado exige `clientes.documento` (403 "
        "`sem_permissao`). Cliente anonimizado não se altera: 409 `cliente_anonimizado`. "
        "404 `cliente_nao_encontrado` ou `lista_nao_encontrada`; 409 "
        "`documento_ja_cadastrado`; 422 `dados_invalidos` (documento que não confere com o "
        "tipo de pessoa, nome fantasia em pessoa física). A auditoria registra quais campos "
        "mudaram, sem os valores (dados pessoais não vão para a trilha)."
    ),
)
async def alterar_cliente(
    customer_id: UUID, body: CustomerUpdate, ctx: EditarCliente, db: DbDep
) -> CustomerOut:
    try:
        return await service.update_customer(
            db, ctx.tenant_id, ctx.actor, customer_id, body, can_document=_ve_documento(ctx)
        )
    except service.PartyError as e:
        raise _erro(e) from None


@router.post(
    "/customers/{customer_id}/anonymize",
    tags=["clientes"],
    response_model=CustomerOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Anonimizar cliente (pedido do titular, LGPD)",
    description=(
        "Exige `clientes.anonimizar` (só o dono). **Irreversível.** Troca o nome por "
        '"Cliente anonimizado", apaga documento, contatos, observações e endereços, retira o '
        "consentimento e a lista de preço e inativa o cadastro. O `id` continua, para os "
        "pedidos antigos, que também perdem a cópia de nome, documento, contatos e endereço "
        "(ADR-0022). Registra o motivo na auditoria. 404 `cliente_nao_encontrado`; 409 "
        "`cliente_anonimizado` se já foi; 409 `cliente_com_pedido_em_andamento` se há pedido "
        "entre fechado e despachado (termine ou cancele antes)."
    ),
)
async def anonimizar_cliente(
    customer_id: UUID, body: AnonymizeIn, ctx: Anonimizar, db: DbDep
) -> CustomerOut:
    try:
        return await service.anonymize_customer(
            db, ctx.tenant_id, ctx.actor, customer_id, body.reason
        )
    except service.PartyError as e:
        raise _erro(e) from None


# ---------- fornecedores ----------


@router.get(
    "/suppliers",
    tags=["fornecedores"],
    response_model=SupplierPage,
    responses=error_responses(401, 403, 409, 422),
    summary="Fornecedores, por nome",
    description="Exige `fornecedores.ver`. Por padrão só ativos. 422 `cursor_invalido`.",
)
async def listar_fornecedores(
    ctx: VerFornecedor,
    db: DbDep,
    q: Q = None,
    status: PartyStatus | None = "ativo",
    limit: Limit = 50,
    cursor: Cursor = None,
) -> SupplierPage:
    try:
        return await service.list_suppliers(
            db, ctx.tenant_id, q=q, status=status, limit=limit, cursor=cursor
        )
    except service.PartyError as e:
        raise _erro(e) from None


@router.post(
    "/suppliers",
    tags=["fornecedores"],
    response_model=SupplierOut,
    status_code=201,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Cadastrar fornecedor",
    description=(
        "Exige `fornecedores.editar`. Documento único por empresa: 409 `documento_ja_cadastrado`."
    ),
)
async def criar_fornecedor(body: SupplierCreate, ctx: EditarFornecedor, db: DbDep) -> SupplierOut:
    try:
        return await service.create_supplier(db, ctx.tenant_id, ctx.actor, body)
    except service.PartyError as e:
        raise _erro(e) from None


@router.get(
    "/suppliers/{supplier_id}",
    tags=["fornecedores"],
    response_model=SupplierOut,
    responses=error_responses(401, 403, 404, 409),
    summary="Fornecedor",
    description="Exige `fornecedores.ver`. 404 `fornecedor_nao_encontrado`.",
)
async def ver_fornecedor(supplier_id: UUID, ctx: VerFornecedor, db: DbDep) -> SupplierOut:
    try:
        return await service.get_supplier(db, ctx.tenant_id, supplier_id)
    except service.PartyError as e:
        raise _erro(e) from None


@router.patch(
    "/suppliers/{supplier_id}",
    tags=["fornecedores"],
    response_model=SupplierOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Alterar fornecedor",
    description=(
        "Exige `fornecedores.editar`. Só os campos enviados mudam. Fornecedor não se apaga: "
        "fica `inativo`. 404 `fornecedor_nao_encontrado`; 409 `documento_ja_cadastrado`."
    ),
)
async def alterar_fornecedor(
    supplier_id: UUID, body: SupplierUpdate, ctx: EditarFornecedor, db: DbDep
) -> SupplierOut:
    try:
        return await service.update_supplier(db, ctx.tenant_id, ctx.actor, supplier_id, body)
    except service.PartyError as e:
        raise _erro(e) from None
