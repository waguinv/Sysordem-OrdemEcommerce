"""Rotas de login (ADR-0015): sessão opaca em cookie HttpOnly."""

import logging

from fastapi import APIRouter, Depends, Request, Response, status

from sysordem_api.auth import service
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
from sysordem_api.auth.schemas import LoginRequest, SessionOut, UserOut
from sysordem_api.config import Settings
from sysordem_api.errors import AppError, error_responses

log = logging.getLogger(__name__)
router = APIRouter(tags=["auth"])

CREDENCIAIS_INVALIDAS = AppError(401, "credenciais_invalidas", "E-mail ou senha inválidos.")


def _set_cookie(response: Response, settings: Settings, issued: service.IssuedSession) -> None:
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


def _session_out(issued: service.IssuedSession) -> SessionOut:
    return SessionOut(
        user=UserOut(id=issued.user.id, email=issued.user.email, name=issued.user.name),
        expires_at=issued.session.idle_expires_at,
    )


def _client_ip(request: Request) -> str:
    # Atrás do app web, o uvicorn usa X-Forwarded-For só de proxies confiáveis
    # (--proxy-headers + FORWARDED_ALLOW_IPS); aqui já chega o IP real.
    return request.client.host if request.client else "desconhecido"


@router.post(
    "/auth/login",
    response_model=SessionOut,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403, 422, 429),
    summary="Entrar com e-mail e senha",
    description=(
        "Cria a sessão e devolve o cookie HttpOnly. Erro 401 usa sempre a mesma mensagem, "
        "exista ou não o e-mail. 429 quando há tentativas demais."
    ),
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> SessionOut:
    email = service.normalize_email(body.email)
    ip = _client_ip(request)
    limiter = LoginLimiter(
        redis,
        settings.login_window_s,
        settings.login_max_failures_per_email,
        settings.login_max_failures_per_ip,
    )
    wait = await limiter.blocked_for(email, ip)
    if wait:
        response.headers["Retry-After"] = str(wait)
        raise AppError(
            429,
            "tentativas_demais",
            "Muitas tentativas. Aguarde alguns minutos e tente de novo.",
            {"retry_after_s": wait},
        )

    user = await service.authenticate(db, email, body.password)
    if user is None:
        await limiter.record_failure(email, ip)
        log.info("login recusado")  # sem e-mail nem IP no log (dados pessoais)
        raise CREDENCIAIS_INVALIDAS

    await limiter.reset_email(email)
    issued = await service.issue_session(db, user, settings)
    _set_cookie(response, settings, issued)
    return _session_out(issued)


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
    _set_cookie(response, settings, issued)
    return _session_out(issued)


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
    return UserOut(id=current.user.id, email=current.user.email, name=current.user.name)


__all__ = ["NAO_AUTENTICADO", "router"]
