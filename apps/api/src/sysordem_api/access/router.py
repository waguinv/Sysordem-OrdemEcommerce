"""Rotas de convites e recuperação de senha (FND-004, ADR-0028).

Permissões:
- `membros.ver`: listar convites pendentes;
- `membros.gerenciar`: convidar e cancelar convite (só um dono convida outro dono);
- sem login: ler e aceitar convite, pedir e concluir a troca de senha (com limite de tentativas).
"""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from sysordem_api.access import service
from sysordem_api.access.schemas import (
    InviteAcceptIn,
    InviteAcceptOut,
    InviteCreate,
    InviteLookupIn,
    InviteLookupOut,
    InviteOut,
    PasswordResetConfirm,
    PasswordResetRequest,
    SignupIn,
)
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, OptionalSessionDep, RedisDep, SettingsDep
from sysordem_api.auth.router import INDISPONIVEL, session_out, set_session_cookie
from sysordem_api.auth.schemas import SessionOut
from sysordem_api.auth.service import hash_token, normalize_email
from sysordem_api.config import Settings
from sysordem_api.errors import AppError, error_responses
from sysordem_api.mailer import MailerDep, try_send
from sysordem_api.tenants.deps import TenantContext, require_permission
from sysordem_api.tenants.permissions import Permission

log = logging.getLogger(__name__)
router = APIRouter(tags=["acesso"])

VerMembros = Annotated[TenantContext, Depends(require_permission(Permission.MEMBROS_VER))]
GerenciarMembros = Annotated[
    TenantContext, Depends(require_permission(Permission.MEMBROS_GERENCIAR))
]
_CSRF = [Depends(require_csrf_header)]

_ERRORS: dict[str, tuple[int, str]] = {
    "sem_permissao": (403, "Só um dono convida ou cancela convite de dono."),
    "ja_e_membro": (409, "Essa pessoa já faz parte da empresa."),
    "convite_nao_encontrado": (404, "Convite não encontrado."),
    "convite_invalido": (400, "Convite inválido ou vencido. Peça um novo convite."),
    "convite_de_outro_email": (409, "Este convite é para outro e-mail. Entre com a conta certa."),
    "entre_para_aceitar": (409, "Já existe conta com este e-mail. Entre para aceitar o convite."),
    "dados_invalidos": (422, "Informe nome e senha para criar a conta."),
    "token_invalido": (400, "Link inválido ou vencido. Peça um novo."),
    "email_ja_cadastrado": (
        409,
        'Já existe conta com este e-mail. Entre ou use "Esqueci a senha".',
    ),
    "cadastro_fechado": (403, "O cadastro de novas contas está fechado no momento."),
    "tentativas_demais": (429, "Muitas tentativas. Aguarde alguns minutos e tente de novo."),
}


def _erro(e: service.AccessError) -> AppError:
    status_code, message = _ERRORS[e.code]
    if e.retry_after_s is not None:
        wait = e.retry_after_s
        return AppError(
            status_code,
            e.code,
            message,
            {"retry_after_s": wait},
            headers={"Retry-After": str(wait)},
        )
    return AppError(status_code, e.code, message)


async def _limit(redis: Redis, cfg: Settings, key: str, maximum: int) -> None:
    try:
        await service.check_limit(redis, key, maximum, cfg.login_window_s)
    except RedisError:
        log.error("controle de tentativas indisponível (Redis)")
        raise INDISPONIVEL from None
    except service.AccessError as e:
        raise _erro(e) from None


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


@router.post(
    "/tenant/invites",
    response_model=InviteOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=error_responses(401, 402, 403, 409, 422),
    summary="Convidar alguém para a empresa por e-mail",
    description=(
        "Exige `membros.gerenciar`; convidar `dono` exige ser dono (403 `sem_permissao`). Envia "
        "um link que vale 7 dias. Convidar de novo o mesmo e-mail cancela o link anterior e manda "
        "outro. 409 `ja_e_membro`. Entra na auditoria (sem o e-mail). 402 `assinatura_bloqueada` "
        "ou `limite_do_plano` (convites pendentes contam como usuários, ADR-0040)."
    ),
)
async def convidar(
    body: InviteCreate,
    ctx: GerenciarMembros,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> InviteOut:
    try:
        return await service.create_invite(db, ctx, body, settings, mailer)
    except service.AccessError as e:
        raise _erro(e) from None


@router.get(
    "/tenant/invites",
    response_model=list[InviteOut],
    responses=error_responses(401, 403, 409),
    summary="Convites pendentes da empresa",
    description="Exige `membros.ver`. Só os que não foram aceitos, cancelados nem venceram.",
)
async def listar_convites(ctx: VerMembros, db: DbDep) -> list[InviteOut]:
    return await service.list_invites(db, ctx.tenant_id)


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
    try:
        await service.cancel_invite(db, ctx, invite_id)
    except service.AccessError as e:
        raise _erro(e) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/invites/lookup",
    response_model=InviteLookupOut,
    dependencies=_CSRF,
    responses=error_responses(400, 422, 429, 503),
    summary="Ler um convite pelo token do e-mail",
    description=(
        "Sem login. Mostra empresa, e-mail e papel para a tela de aceite. 400 `convite_invalido` "
        "(desconhecido, vencido, cancelado ou já usado: mesma resposta). 429 `tentativas_demais`."
    ),
)
async def ler_convite(
    body: InviteLookupIn, request: Request, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> InviteLookupOut:
    await _limit(redis, settings, f"ip:{_ip(request)}", settings.access_max_per_ip)
    try:
        return await service.lookup_invite(db, body.token)
    except service.AccessError as e:
        raise _erro(e) from None


@router.post(
    "/invites/accept",
    response_model=InviteAcceptOut,
    dependencies=_CSRF,
    responses=error_responses(400, 402, 409, 422, 429, 503),
    summary="Aceitar um convite",
    description=(
        "Com sessão: a conta logada precisa ter o e-mail convidado (409 `convite_de_outro_email`). "
        "Sem sessão e sem conta: `name` e `password` criam a conta e a sessão (cookie). Sem sessão "
        "com conta existente: 409 `entre_para_aceitar`. Sem `name`/`password` quando precisa: "
        "422 `dados_invalidos`. 400 `convite_invalido`; 409 `ja_e_membro`. Entra na auditoria."
    ),
)
async def aceitar_convite(
    body: InviteAcceptIn,
    request: Request,
    response: Response,
    session: OptionalSessionDep,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> InviteAcceptOut:
    await _limit(redis, settings, f"ip:{_ip(request)}", settings.access_max_per_ip)
    try:
        done = await service.accept_invite(
            db,
            body.token,
            body.name,
            body.password,
            session,
            settings,
            request.state.request_id,
        )
    except service.AccessError as e:
        raise _erro(e) from None
    if done.issued is not None:
        set_session_cookie(response, settings, done.issued)
    return done.out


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
async def pedir_troca_de_senha(
    body: PasswordResetRequest,
    request: Request,
    background: BackgroundTasks,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> Response:
    email = normalize_email(body.email)
    await _limit(redis, settings, f"ip:{_ip(request)}", settings.access_max_per_ip)
    await _limit(redis, settings, f"senha:{hash_token(email).hex()}", settings.access_max_per_email)
    mail = await service.request_reset(db, email, settings)
    if mail is not None:
        # Depois da resposta: o tempo não revela se a conta existe.
        background.add_task(try_send, mailer, mail)
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post(
    "/auth/password-reset/confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_CSRF,
    responses=error_responses(400, 422, 429, 503),
    summary="Trocar a senha com o link do e-mail",
    description=(
        "Sem login. Troca a senha, inutiliza o link e encerra todas as sessões da conta. "
        "400 `token_invalido` (desconhecido, vencido ou já usado: mesma resposta). "
        "429 `tentativas_demais`."
    ),
)
async def trocar_senha(
    body: PasswordResetConfirm, request: Request, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> Response:
    await _limit(redis, settings, f"ip:{_ip(request)}", settings.access_max_per_ip)
    try:
        await service.confirm_reset(db, body.token, body.new_password)
    except service.AccessError as e:
        raise _erro(e) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/auth/signup",
    response_model=SessionOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=_CSRF,
    responses=error_responses(403, 409, 422, 429, 503),
    summary="Criar conta (cadastro aberto)",
    description=(
        "Sem login (ADR-0043). Cria a conta e já devolve a sessão (cookie, como o login); a "
        "empresa vem depois, em POST /tenants, com o teste grátis. 409 `email_ja_cadastrado` "
        "(entre ou troque a senha). 403 `cadastro_fechado` com o cadastro desligado. 429 "
        "`tentativas_demais` por IP e por e-mail; 503 se o controle de tentativas cair."
    ),
)
async def criar_conta(
    body: SignupIn,
    request: Request,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> SessionOut:
    if not settings.signup_enabled:
        raise _erro(service.AccessError("cadastro_fechado"))
    if not body.name.strip():
        raise AppError(422, "dados_invalidos", "Informe o seu nome.")
    email = normalize_email(body.email)
    await _limit(redis, settings, f"ip:{_ip(request)}", settings.access_max_per_ip)
    await _limit(
        redis, settings, f"cadastro:{hash_token(email).hex()}", settings.access_max_per_email
    )
    try:
        issued = await service.signup(db, body.name, email, body.password, settings)
    except service.AccessError as e:
        raise _erro(e) from None
    log.info("conta criada pelo cadastro aberto")  # sem e-mail, nome nem IP (dados pessoais)
    set_session_cookie(response, settings, issued)
    return session_out(issued)
