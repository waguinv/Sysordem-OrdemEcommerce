"""Proteção CSRF (ADR-0015 §4): métodos que alteram dados exigem um cabeçalho próprio.

Navegadores não enviam cabeçalho personalizado para outra origem sem CORS, e a API não libera CORS.
"""

from typing import Annotated

from fastapi import Header

from sysordem_api.errors import AppError

CSRF_HEADER_VALUE = "sysordem"


async def require_csrf_header(
    x_requested_with: Annotated[
        str | None,
        Header(description=f'Obrigatório em chamadas que alteram dados: "{CSRF_HEADER_VALUE}".'),
    ] = None,
) -> None:
    if x_requested_with != CSRF_HEADER_VALUE:
        raise AppError(403, "csrf", "Requisição recusada.")
