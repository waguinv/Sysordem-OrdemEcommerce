"""Rotas de empresas: listar, escolher a ativa, criar, editar e gerenciar membros.

Permissões (TEN-002, ADR-0017): cada rota declara a permissão; o backend é a autoridade.
"""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.exc import IntegrityError

from sysordem_api.audit.service import Actor
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, SessionDep
from sysordem_api.db import set_rls_context
from sysordem_api.errors import AppError, error_responses
from sysordem_api.plans import service as plans
from sysordem_api.tenants import service
from sysordem_api.tenants.deps import (
    SEM_PERMISSAO,
    TenantContext,
    TenantDep,
    require_permission,
)
from sysordem_api.tenants.permissions import Permission, Role
from sysordem_api.tenants.schemas import (
    ActiveTenantRequest,
    MemberOut,
    MemberRoleUpdate,
    PermissionsOut,
    TenantCreate,
    TenantOut,
    TenantUpdate,
)

router = APIRouter(tags=["empresas"])

NAO_ENCONTRADA = AppError(404, "empresa_nao_encontrada", "Empresa não encontrada.")
MEMBRO_NAO_ENCONTRADO = AppError(404, "membro_nao_encontrado", "Membro não encontrado.")
ULTIMO_DONO = AppError(
    409, "ultimo_dono", "A empresa precisa de pelo menos um dono. Defina outro dono antes."
)
_MEMBER_ERRORS = {
    "sem_permissao": SEM_PERMISSAO,
    "membro_nao_encontrado": MEMBRO_NAO_ENCONTRADO,
    "ultimo_dono": ULTIMO_DONO,
}

EditarEmpresa = Annotated[TenantContext, Depends(require_permission(Permission.EMPRESA_EDITAR))]
VerMembros = Annotated[TenantContext, Depends(require_permission(Permission.MEMBROS_VER))]
GerenciarMembros = Annotated[
    TenantContext, Depends(require_permission(Permission.MEMBROS_GERENCIAR))
]


def _member_out(m: service.Member) -> MemberOut:
    return MemberOut(
        user_id=m.user_id,
        name=m.name,
        email=m.email,
        role=cast(Role, m.role),
        joined_at=m.joined_at,
    )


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
    responses=error_responses(401, 402, 403, 409, 422),
    summary="Criar empresa (o usuário vira dono e ela fica ativa)",
    description=(
        "A empresa nasce no teste grátis de 14 dias (ADR-0040). 409 `slug_em_uso` quando o "
        "endereço já pertence a outra empresa; 409 `teste_ja_usado` quando a pessoa já é dona "
        "de uma empresa em teste; 402 `assinatura_bloqueada` quando é dona de uma empresa "
        "bloqueada por atraso."
    ),
)
async def criar(body: TenantCreate, current: SessionDep, db: DbDep, request: Request) -> TenantOut:
    actor = Actor(user_id=current.user.id, origin="api", request_id=request.state.request_id)
    day = plans.today()
    await set_rls_context(db, current.user.id)  # só os vínculos do próprio usuário
    await plans.ensure_can_create_tenant(
        db, current.user.id, day, one_trial=request.app.state.settings.trial_one_per_owner
    )
    try:
        tenant = await service.create(
            db, current.user.id, current.session.id, body.name, body.slug, actor, day
        )
    except IntegrityError:
        await db.rollback()
        raise AppError(409, "slug_em_uso", "Esse endereço já está em uso. Escolha outro.") from None
    return TenantOut(id=tenant.id, name=tenant.name, slug=tenant.slug, role="dono")


@router.patch(
    "/tenant",
    response_model=TenantOut,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403, 409, 422),
    summary="Alterar o nome da empresa ativa",
    description="Exige `empresa.editar` (403 `sem_permissao`). O endereço (slug) não muda aqui.",
)
async def editar(body: TenantUpdate, ctx: EditarEmpresa, db: DbDep) -> TenantOut:
    tenant = await service.rename(db, ctx.tenant_id, body.name, ctx.actor)
    return TenantOut(id=tenant.id, name=tenant.name, slug=tenant.slug, role=ctx.role)


# ---------- permissões e membros (ADR-0017) ----------


@router.get(
    "/me/permissions",
    response_model=PermissionsOut,
    responses=error_responses(401, 409),
    summary="Papel e permissões do usuário na empresa ativa",
    description=(
        "Para a interface mostrar ou esconder opções. O backend confere a permissão em cada "
        "rota, de qualquer forma. 409 `sem_empresa_ativa` sem empresa escolhida."
    ),
)
async def permissoes(ctx: TenantDep) -> PermissionsOut:
    return PermissionsOut(role=cast(Role, ctx.role), permissions=sorted(ctx.permissions))


@router.get(
    "/tenant/members",
    response_model=list[MemberOut],
    responses=error_responses(401, 403, 409),
    summary="Membros da empresa ativa",
    description="Exige `membros.ver` (403 `sem_permissao`). Ordenados por nome.",
)
async def listar_membros(ctx: VerMembros, db: DbDep) -> list[MemberOut]:
    return [_member_out(m) for m in await service.list_members(db, ctx.tenant_id)]


@router.patch(
    "/tenant/members/{user_id}",
    response_model=MemberOut,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403, 404, 409, 422),
    summary="Trocar o papel de um membro",
    description=(
        "Exige `membros.gerenciar`. Só um dono concede, altera ou retira o papel `dono` "
        "(senão 403 `sem_permissao`). 404 `membro_nao_encontrado` se a pessoa não é membro "
        "desta empresa. 409 `ultimo_dono` ao rebaixar o único dono."
    ),
)
async def alterar_membro(
    user_id: UUID, body: MemberRoleUpdate, ctx: GerenciarMembros, db: DbDep
) -> MemberOut:
    try:
        member = await service.change_role(db, ctx.tenant_id, ctx.actor, user_id, body.role)
    except service.MemberError as e:
        raise _MEMBER_ERRORS[e.code] from None
    return _member_out(member)


@router.delete(
    "/tenant/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403, 404, 409),
    summary="Remover um membro (ou sair da empresa)",
    description=(
        "Remover outra pessoa exige `membros.gerenciar`, e remover um dono exige ser dono. "
        "Qualquer membro pode remover o próprio vínculo (sair da empresa). "
        "404 `membro_nao_encontrado`; 409 `ultimo_dono` ao remover o único dono."
    ),
)
async def remover_membro(user_id: UUID, ctx: TenantDep, db: DbDep) -> Response:
    try:
        await service.remove_member(db, ctx.tenant_id, ctx.actor, user_id, ctx.session_id)
    except service.MemberError as e:
        raise _MEMBER_ERRORS[e.code] from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
