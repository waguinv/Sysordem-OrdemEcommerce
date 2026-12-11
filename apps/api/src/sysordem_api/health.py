"""Verificações de vida (liveness) e prontidão (readiness).

/health/live  -> o processo responde; não depende de nada externo.
/health/ready -> banco e Redis respondem; usado pelo orquestrador antes de mandar tráfego.
A resposta de prontidão nunca inclui mensagens de erro, para não expor detalhes internos.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

Check = Callable[[], Awaitable[None]]

log = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["saúde"])


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    checks: dict[str, Check] = request.app.state.checks
    timeout: float = request.app.state.ready_timeout_s
    results: dict[str, str] = {}
    for name, check in checks.items():
        try:
            await asyncio.wait_for(check(), timeout=timeout)
            results[name] = "ok"
        except Exception as exc:  # qualquer falha deixa o serviço "não pronto"
            # Só o tipo da exceção vai para o log: mensagens podem conter a URL com senha.
            log.warning("verificação de prontidão falhou: %s (%s)", name, type(exc).__name__)
            results[name] = "falhou"
    healthy = all(v == "ok" for v in results.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "indisponivel", "checks": results},
    )
