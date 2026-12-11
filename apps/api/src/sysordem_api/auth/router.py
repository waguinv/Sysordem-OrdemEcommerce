"""Rotas de login (contrato). A implementação entra na tarefa FND-002; até lá respondem 501."""

from fastapi import APIRouter, Depends, Response, status

from sysordem_api.auth.csrf import require_csrf_header
from sysordem_api.auth.schemas import LoginRequest, SessionOut, UserOut
from sysordem_api.errors import AppError, error_responses

router = APIRouter(tags=["auth"])

_NAO_IMPLEMENTADO = AppError(501, "nao_implementado", "Ainda não implementado.")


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
async def login(body: LoginRequest, response: Response) -> SessionOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/auth/refresh",
    response_model=SessionOut,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(401, 403),
    summary="Trocar o token da sessão",
    description="Revoga o token atual e devolve um novo cookie. 401 se a sessão não vale mais.",
)
async def refresh(response: Response) -> SessionOut:
    raise _NAO_IMPLEMENTADO


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf_header)],
    responses=error_responses(403),
    summary="Sair",
    description="Revoga a sessão atual e apaga o cookie. Responde 204 mesmo sem sessão.",
)
async def logout(response: Response) -> None:
    raise _NAO_IMPLEMENTADO


@router.get(
    "/me",
    response_model=UserOut,
    responses=error_responses(401),
    summary="Usuário da sessão atual",
)
async def me() -> UserOut:
    raise _NAO_IMPLEMENTADO
