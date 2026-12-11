"""Rotas de empresas: listar as do usuário, escolher a ativa e criar (onboarding)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import IntegrityError

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, SessionDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.tenants import service
from sysordem_api.tenants.deps import TenantDep
from sysordem_api.tenants.schemas import ActiveTenantRequest, TenantCreate, TenantOut

router = APIRouter(tags=["empresas"])

NAO_ENCONTRADA = AppError(404, "empresa_nao_encontrada", "Empresa não encontrada.")


@router.get(
    "/me/tenants",
    response_model=list[TenantOut],
    responses=error_responses(401),
    summary="Empresas em que o usuário tem acesso",
)
async def listar(current: SessionDep, db: DbDep) -> list[TenantOut]:
    rows = await service.list_for_user(db, current.user.id)
    return [TenantOut(id=t.id, name=t.name, slug=t.slug, role=role) for t, role in rows]


@router.put(
    "/auth/active-tenant",
    response_model=TenantOut,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403, 404, 422),
    summary="Escolher a empresa ativa da sessão",
    description="404 se o usuário não tem vínculo com a empresa (sem revelar se ela existe).",
)
async def escolher(body: ActiveTenantRequest, current: SessionDep, db: DbDep) -> TenantOut:
    found = await service.membership(db, current.user.id, body.tenant_id)
    if found is None:
        raise NAO_ENCONTRADA
    tenant, role = found
    await service.set_active(db, current.session.id, tenant.id)
    return TenantOut(id=tenant.id, name=tenant.name, slug=tenant.slug, role=role)


@router.get(
    "/tenant",
    response_model=TenantOut,
    responses=error_responses(401, 409),
    summary="Empresa ativa",
    description="409 sem_empresa_ativa quando a sessão ainda não escolheu empresa.",
)
async def ativa(ctx: TenantDep) -> TenantOut:
    return TenantOut(id=ctx.tenant.id, name=ctx.tenant.name, slug=ctx.tenant.slug, role=ctx.role)


@router.post(
    "/tenants",
    response_model=TenantOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403, 409, 422),
    summary="Criar empresa (o usuário vira dono e ela fica ativa)",
    description="409 slug_em_uso quando o endereço já pertence a outra empresa.",
)
async def criar(body: TenantCreate, current: SessionDep, db: DbDep) -> TenantOut:
    try:
        tenant = await service.create(db, current.user.id, current.session.id, body.name, body.slug)
    except IntegrityError:
        await db.rollback()
        raise AppError(409, "slug_em_uso", "Esse endereço já está em uso. Escolha outro.") from None
    return TenantOut(id=tenant.id, name=tenant.name, slug=tenant.slug, role="dono")
