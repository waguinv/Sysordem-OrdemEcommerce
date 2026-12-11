"""Envelope de erro único (spec 06) e identificador de requisição.

Todo erro sai como {"code", "message", "details", "request_id"}. Nunca inclui stack trace.
"""

import logging
import secrets
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any | None = None
    request_id: str


class AppError(Exception):
    """Erro de negócio com código estável para o frontend tratar."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def _request_id(request: Request) -> str:
    rid: str = getattr(request.state, "request_id", "")
    return rid


def _error(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> Response:
    body = ErrorBody(code=code, message=message, details=details, request_id=_request_id(request))
    return JSONResponse(status_code=status, content=body.model_dump(), headers=headers)


# Respostas de erro documentadas no contrato, por status.
def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {s: {"model": ErrorBody} for s in statuses}


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Gerado no servidor: um ID vindo do cliente poderia poluir ou forjar logs.
        request.state.request_id = secrets.token_hex(8)
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request.state.request_id
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> Response:
        return _error(request, exc.status, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> Response:
        # Só local e tipo de cada erro: o valor enviado (ex.: senha) não volta na resposta.
        details = [{"loc": list(e["loc"]), "type": e["type"]} for e in exc.errors()]
        return _error(request, 422, "dados_invalidos", "Dados inválidos.", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        codes = {404: "nao_encontrado", 405: "metodo_nao_permitido"}
        code = codes.get(exc.status_code, "erro_http")
        return _error(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> Response:
        log.error("erro inesperado (%s) request_id=%s", type(exc).__name__, _request_id(request))
        return _error(request, 500, "erro_interno", "Erro interno. Tente novamente.")
