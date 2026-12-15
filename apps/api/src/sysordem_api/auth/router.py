"""Rotas de login (ADR-0015): sessão opaca em cookie HttpOnly."""

import logging

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from sysordem_api.auth import mfa, service
from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.deps import (
    NAO_AUTENTICADO,
    DbDep,
    OptionalSessionDep,
    RedisDep,
    SessionDep,
    SettingsDep,
)
from sysordem_api.auth.ratelimit import LoginLimiter
from sysordem_api.auth.schemas import LoginRequest, MfaChallengeOut, SessionOut, UserOut
from sysordem_api.config import Settings
from sysordem_api.db import utcnow
from sysordem_api.errors import AppError, ErrorBody, error_responses

log = logging.getLogger(__name__)
router = APIRouter(tags=["auth"])

CREDENCIAIS_INVALIDAS = AppError(401, "credenciais_invalidas", "E-mail ou senha inválidos.")
INDISPONIVEL = AppError(
    503, "servico_indisponivel", "Login indisponível no momento. Tente de novo em instantes."
)

_LOGIN_RESPONSES = error_responses(401, 403, 422, 503) | {
    202: {
        "model": MfaChallengeOut,
        "description": (
            "Senha certa, mas a pessoa tem a verificação em duas etapas ligada (ADR-0039): sem "
            "cookie; conclua em POST /auth/mfa/verify."
        ),
    },
    429: {
        "model": ErrorBody,
        "description": "Tentativas demais.",
        "headers": {
            "Retry-After": {
                "description": "Segundos até poder tentar de novo.",
                "schema": {"type": "integer"},
            }
        },
    },
}


def set_session_cookie(
    response: Response, settings: Settings, issued: service.IssuedSession
) -> None:
    remaining = issued.session.absolute_expires_at - issued.session.created_at
    response.set_cookie(
        key=settings.cookie_name,
        value=issued.token,
        max_age=int(remaining.total_seconds()),
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _clear_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def session_out(issued: service.IssuedSession) -> SessionOut:
    return SessionOut(
        user=UserOut(id=issued.user.id, email=issued.user.email, name=issued.user.name),
        expires_at=issued.session.idle_expires_at,
    )


def _client_ip(request: Request) -> str:
    # O ProxyHeadersMiddleware (main.py) já trocou o IP do proxy confiável pelo IP real.
    return request.client.host if request.client else "desconhecido"


@router.post(
    "/auth/login",
    response_model=SessionOut,
    dependencies=[Depends(require_csrf_header)],
    responses=_LOGIN_RESPONSES,
    summary="Entrar com e-mail e senha",
    description=(
        "Cria a sessão e devolve o cookie HttpOnly. Erro 401 usa sempre a mesma mensagem, "
        "exista ou não o e-mail. 429 quando há tentativas demais (ver Retry-After). "
        "503 se o controle de tentativas estiver fora do ar (falha fechada). 202 sem cookie "
        "quando falta a segunda etapa (ADR-0039)."
    ),
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> SessionOut | JSONResponse:
    email = service.normalize_email(body.email)
    ip = _client_ip(request)
    limiter = LoginLimiter(
        redis,
        settings.login_window_s,
        settings.login_max_failures_per_email,
        settings.login_max_failures_per_ip,
    )
    try:
        wait = await limiter.attempt(email, ip)
    except RedisError:
        # Falha fechada: sem o controle de tentativas, o login não fica aberto a força bruta.
        log.error("controle de tentativas indisponível (Redis)")
        raise INDISPONIVEL from None
    if wait:
        raise AppError(
            429,
            "tentativas_demais",
            "Muitas tentativas. Aguarde alguns minutos e tente de novo.",
            {"retry_after_s": wait},
            headers={"Retry-After": str(wait)},
        )

    user = await service.authenticate(db, email, body.password)
    if user is None:
        log.info("login recusado")  # sem e-mail nem IP no log (dados pessoais)
        raise CREDENCIAIS_INVALIDAS

    try:
        await limiter.reset_email(email)
    except RedisError:
        log.warning("não foi possível zerar o contador de tentativas (Redis)")
    if user.mfa_enabled_at is not None:
        # Senha certa, falta o código (ADR-0039 §5): nada de cookie ainda.
        try:
            challenge, expires = await mfa.new_challenge(redis, user.id, utcnow())
        except RedisError:
            log.error("desafio da segunda etapa indisponível (Redis)")
            raise INDISPONIVEL from None
        out = MfaChallengeOut(challenge=challenge, expires_at=expires)
        return JSONResponse(status_code=202, content=out.model_dump(mode="json"))
    issued = await service.issue_session(db, user, settings)
    set_session_cookie(response, settings, issued)
    return session_out(issued)


@router.post(
    "/auth/refresh",
    response_model=SessionOut,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403),
    summary="Trocar o token da sessão",
    description="Revoga o token atual e devolve um novo cookie. 401 se a sessão não vale mais.",
)
async def refresh(
    current: SessionDep, response: Response, db: DbDep, settings: SettingsDep
) -> SessionOut:
    issued = await service.rotate(db, current.session, current.user, settings)
    if issued is None:  # outra aba já trocou este token
        raise NAO_AUTENTICADO
    set_session_cookie(response, settings, issued)
    return session_out(issued)


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(403),
    summary="Sair",
    description="Revoga a sessão atual e apaga o cookie. Responde 204 mesmo sem sessão.",
)
async def logout(
    current: OptionalSessionDep, response: Response, db: DbDep, settings: SettingsDep
) -> None:
    if current is not None:
        await service.revoke(db, current.session.id)
    _clear_cookie(response, settings)


@router.get(
    "/me",
    response_model=UserOut,
    responses=error_responses(401),
    summary="Usuário da sessão atual",
)
async def me(current: SessionDep) -> UserOut:
    return UserOut(
        id=current.user.id,
        email=current.user.email,
        name=current.user.name,
        active_tenant_id=current.session.active_tenant_id,
    )


__all__ = ["NAO_AUTENTICADO", "router"]
