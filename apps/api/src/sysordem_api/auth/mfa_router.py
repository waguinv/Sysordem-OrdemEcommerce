"""Rotas da verificação em duas etapas (FND-003, ADR-0039).

- `POST /auth/mfa/verify` conclui o login de quem tem a verificação ligada (o login respondeu 202).
- `/me/mfa/*` são da própria pessoa logada: ver, ativar, gerar códigos de recuperação e desativar.

Nenhuma rota registra código, segredo ou código de recuperação em log.
"""

import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Response, status
from redis.exceptions import RedisError
from sqlalchemy import select

from sysordem_api.auth import mfa, service
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import DbDep, RedisDep, SessionDep, SettingsDep
from sysordem_api.auth.models import User
from sysordem_api.auth.router import INDISPONIVEL, session_out, set_session_cookie
from sysordem_api.auth.schemas import (
    MfaCodeRequest,
    MfaEventOut,
    MfaSetupOut,
    MfaStatusOut,
    MfaVerifyRequest,
    RecoveryCodesOut,
    SessionOut,
)
from sysordem_api.db import utcnow
from sysordem_api.errors import AppError, error_responses

log = logging.getLogger(__name__)
router = APIRouter(tags=["auth"])

_CSRF = [Depends(require_csrf_header)]

ERRORS: dict[str, tuple[int, str]] = {
    "codigo_invalido_login": (401, "Código inválido. Confira o aplicativo e tente de novo."),
    "codigo_invalido": (422, "Código inválido. Confira o aplicativo e tente de novo."),
    "desafio_expirado": (401, "O tempo para digitar o código acabou. Entre de novo com a senha."),
    "mfa_indisponivel": (
        409,
        "A verificação em duas etapas ainda não está disponível. Fale com o suporte SysOrdem.",
    ),
    "mfa_ja_ativa": (409, "A verificação em duas etapas já está ligada."),
    "mfa_nao_ativa": (409, "A verificação em duas etapas não está ligada."),
    "sem_ativacao_pendente": (409, "Comece a ativação de novo para gerar um novo QR Code."),
    "tentativas_demais": (429, "Muitas tentativas. Aguarde alguns minutos e tente de novo."),
}


def _erro(code: str) -> AppError:
    status_code, message = ERRORS[code]
    public = "codigo_invalido" if code == "codigo_invalido_login" else code
    return AppError(status_code, public, message)


async def _run[T](action: Callable[[], Awaitable[T]]) -> T:
    """Traduz erro de regra em resposta; sem Redis, falha fechada (503)."""
    try:
        return await action()
    except mfa.MfaError as e:
        raise _erro(e.code) from None
    except RedisError:
        log.error("verificação em duas etapas indisponível (Redis)")
        raise INDISPONIVEL from None


@router.post(
    "/auth/mfa/verify",
    response_model=SessionOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429, 503),
    summary="Segunda etapa do login",
    description=(
        "Depois do 202 do login. Recebe o desafio e o código do aplicativo (ou um de recuperação), "
        "cria a sessão e devolve o cookie. 401 `codigo_invalido` (o desafio aceita 5 erros) ou "
        "`desafio_expirado` (5 minutos, ou erros demais: volte para a senha)."
    ),
)
async def verificar(
    body: MfaVerifyRequest,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> SessionOut:
    now = utcnow()

    async def conferir() -> User:
        user_id = await mfa.challenge_user(redis, body.challenge)
        if user_id is None:
            raise mfa.MfaError("desafio_expirado")
        await mfa.check_fails(redis, user_id)
        user = await db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
        if user is None:
            raise mfa.MfaError("desafio_expirado")
        try:
            ok = await mfa.check_code(db, user, body.code, settings, None, now)
        except mfa.MfaError:
            await db.rollback()
            raise
        if not ok:
            await db.rollback()
            await mfa.challenge_failed(redis, body.challenge)
            await mfa.count_fail(redis, user_id)
            log.info("segunda etapa recusada")  # sem usuário nem código no log
            raise mfa.MfaError("codigo_invalido_login")
        if not await mfa.consume_challenge(redis, body.challenge):
            await db.rollback()  # outra requisição usou o mesmo desafio
            raise mfa.MfaError("desafio_expirado")
        return user

    user = await _run(conferir)
    issued = await service.issue_session(db, user, settings, mfa_verified_at=now)
    set_session_cookie(response, settings, issued)
    return session_out(issued)


@router.get(
    "/me/mfa",
    response_model=MfaStatusOut,
    responses=error_responses(401),
    summary="Situação da verificação em duas etapas",
    description=(
        "Da própria pessoa: se está ligada, se é obrigatória para o papel dela e os últimos "
        "eventos."
    ),
)
async def situacao(current: SessionDep, db: DbDep, settings: SettingsDep) -> MfaStatusOut:
    s = await mfa.status(db, current.user, current.session, settings)
    return MfaStatusOut(
        enabled=s.enabled,
        enabled_at=s.enabled_at,
        required=s.required,
        available=s.available,
        session_verified=s.session_verified,
        recovery_codes_left=s.recovery_codes_left,
        recent_events=[
            MfaEventOut.model_validate(
                {
                    "action": e.action,
                    "occurred_at": e.occurred_at,
                    "this_session": e.session_id == current.session.id,
                }
            )
            for e in s.events
        ],
    )


@router.post(
    "/me/mfa/setup",
    response_model=MfaSetupOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409),
    summary="Começar a ativação",
    description=(
        "Gera um segredo pendente (substitui um anterior ainda não confirmado) e devolve o texto "
        "e o endereço otpauth:// para o QR Code. Nada muda até confirmar com um código. 409 se "
        "já está ligada ou se o servidor não tem a chave de cifra."
    ),
)
async def comecar(current: SessionDep, db: DbDep, settings: SettingsDep) -> MfaSetupOut:
    secret, uri = await _run(lambda: mfa.begin_setup(db, current.user, settings))
    return MfaSetupOut(
        secret=mfa.b32(secret),
        otpauth_uri=uri,
        issuer=settings.mfa_issuer,
        account=current.user.email,
    )


@router.post(
    "/me/mfa/confirm",
    response_model=RecoveryCodesOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429, 503),
    summary="Confirmar a ativação",
    description=(
        "Recebe o primeiro código do aplicativo: liga a verificação, marca esta sessão como "
        "verificada, encerra as outras sessões e devolve os 10 códigos de recuperação (só agora)."
    ),
)
async def confirmar(
    body: MfaCodeRequest, current: SessionDep, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> RecoveryCodesOut:
    codes = await _run(
        lambda: mfa.confirm_setup(db, redis, current.user, current.session, body.code, settings)
    )
    return RecoveryCodesOut(codes=codes)


@router.post(
    "/me/mfa/recovery-codes",
    response_model=RecoveryCodesOut,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429, 503),
    summary="Gerar novos códigos de recuperação",
    description="Pede um código válido. Os 10 códigos anteriores deixam de valer.",
)
async def novos_codigos(
    body: MfaCodeRequest, current: SessionDep, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> RecoveryCodesOut:
    codes = await _run(
        lambda: mfa.regenerate_codes(db, redis, current.user, current.session, body.code, settings)
    )
    return RecoveryCodesOut(codes=codes)


@router.post(
    "/me/mfa/disable",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=_CSRF,
    responses=error_responses(401, 403, 409, 422, 429, 503),
    summary="Desligar a verificação em duas etapas",
    description=(
        "Pede um código válido. Apaga o segredo e os códigos de recuperação e encerra as outras "
        "sessões. Dono e administrador perdem acesso às ações sensíveis até ligar de novo."
    ),
)
async def desligar(
    body: MfaCodeRequest, current: SessionDep, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> None:
    await _run(lambda: mfa.disable(db, redis, current.user, current.session, body.code, settings))
