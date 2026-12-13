"""Rotas de convites e recuperação de senha (FND-004, ADR-0028).

Permissões:
- `membros.ver`: listar convites pendentes;
- `membros.gerenciar`: convidar e cancelar convite (só um dono convida outro dono);
- sem login: ler e aceitar convite, pedir e concluir a troca de senha (com limite de tentativas).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from sysordem_api.access.schemas import (
    InviteAcceptIn,
    InviteAcceptOut,
    InviteCreate,
    InviteLookupIn,
    InviteLookupOut,
    InviteOut,
    PasswordResetConfirm,
    PasswordResetRequest,
)
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, OptionalSessionDep
from sysordem_api.errors import AppError, error_responses
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

router = APIRouter(tags=["acesso"])

VerMembros = Annotated[TenantContext, Depends(require_permission(Permission.MEMBROS_VER))]
GerenciarMembros = Annotated[
    TenantContext, Depends(require_permission(Permission.MEMBROS_GERENCIAR))
]
_CSRF = [Depends(require_csrf_header)]

# FND-004 parte 1: as rotas respondem 501 até a parte 2.
_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")


@router.post(
    "/tenant/invites",
    response_model=InviteOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422),
    summary="Convidar alguém para a empresa por e-mail",
    description=(
        "Exige `membros.gerenciar`; convidar `dono` exige ser dono (403 `sem_permissao`). Envia "
        "um link que vale 7 dias. Convidar de novo o mesmo e-mail cancela o link anterior e manda "
        "outro. 409 `ja_e_membro`. Entra na auditoria (sem o e-mail)."
    ),
)
async def convidar(body: InviteCreate, ctx: GerenciarMembros, db: DbDep) -> InviteOut:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/tenant/invites",
    response_model=list[InviteOut],
    responses=error_responses(401, 403, 409),
    summary="Convites pendentes da empresa",
    description="Exige `membros.ver`. Só os que não foram aceitos, cancelados nem venceram.",
)
async def listar_convites(ctx: VerMembros, db: DbDep) -> list[InviteOut]:
    raise _NAO_IMPLEMENTADO


@router.delete(
    "/tenant/invites/{invite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 404, 409),
    summary="Cancelar um convite",
    description=(
        "Exige `membros.gerenciar` (convite de `dono`: só dono). O link para de valer. "
        "404 `convite_nao_encontrado`."
    ),
)
async def cancelar_convite(invite_id: UUID, ctx: GerenciarMembros, db: DbDep) -> Response:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/invites/lookup",
    response_model=InviteLookupOut,
    dependencies=_CSRF,
    responses=error_responses(400, 422, 429),
    summary="Ler um convite pelo token do e-mail",
    description=(
        "Sem login. Mostra empresa, e-mail e papel para a tela de aceite. 400 `convite_invalido` "
        "(desconhecido, vencido, cancelado ou já usado: mesma resposta). 429 `tentativas_demais`."
    ),
)
async def ler_convite(body: InviteLookupIn, db: DbDep) -> InviteLookupOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/invites/accept",
    response_model=InviteAcceptOut,
    dependencies=_CSRF,
    responses=error_responses(400, 409, 422, 429),
    summary="Aceitar um convite",
    description=(
        "Com sessão: a conta logada precisa ter o e-mail convidado (409 `convite_de_outro_email`). "
        "Sem sessão e sem conta: `name` e `password` criam a conta e a sessão (cookie). Sem sessão "
        "com conta existente: 409 `entre_para_aceitar`. Sem `name`/`password` quando precisa: "
        "422 `dados_invalidos`. 400 `convite_invalido`; 409 `ja_e_membro`. Entra na auditoria."
    ),
)
async def aceitar_convite(
    body: InviteAcceptIn, response: Response, session: OptionalSessionDep, db: DbDep
) -> InviteAcceptOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/auth/password-reset",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=_CSRF,
    responses=error_responses(422, 429, 503),
    summary="Pedir o link para trocar a senha",
    description=(
        "Sem login. Responde 202 sempre, exista ou não a conta (não revela e-mails). Se existir, "
        "manda um link que vale 1 hora; pedir de novo invalida o anterior. 429 "
        "`tentativas_demais` por e-mail e por IP; 503 se o controle de tentativas cair."
    ),
)
async def pedir_troca_de_senha(body: PasswordResetRequest, db: DbDep) -> Response:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/auth/password-reset/confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_CSRF,
    responses=error_responses(400, 422, 429),
    summary="Trocar a senha com o link do e-mail",
    description=(
        "Sem login. Troca a senha, inutiliza o link e encerra todas as sessões da conta. "
        "400 `token_invalido` (desconhecido, vencido ou já usado: mesma resposta). "
        "429 `tentativas_demais`."
    ),
)
async def trocar_senha(body: PasswordResetConfirm, db: DbDep) -> Response:
    raise _NAO_IMPLEMENTADO
