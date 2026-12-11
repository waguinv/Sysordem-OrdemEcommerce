"""Verificações de vida (liveness) e prontidão (readiness).

/health/live  -> o processo responde; não depende de nada externo.
/health/ready -> banco e Redis respondem e a API está num papel sujeito ao RLS;
                 usado pelo orquestrador antes de mandar tráfego.
A resposta de prontidão nunca inclui mensagens de erro, para não expor detalhes internos.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

Check = Callable[[], Awaitable[None]]

log = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["saude"])


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    checks: dict[str, Check] = request.app.state.checks
    timeout: float = request.app.state.ready_timeout_s
    names = list(checks)
    # Em paralelo: o tempo total fica limitado a um único timeout.
    outcomes = await asyncio.gather(
        *(asyncio.wait_for(checks[n](), timeout=timeout) for n in names),
        return_exceptions=True,
    )
    results: dict[str, str] = {}
    for name, outcome in zip(names, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            # Só o tipo da exceção vai para o log: mensagens podem conter a URL com senha.
            log.warning("verificação de prontidão falhou: %s (%s)", name, type(outcome).__name__)
            results[name] = "falhou"
        else:
            results[name] = "ok"
    healthy = all(v == "ok" for v in results.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "indisponivel", "checks": results},
    )
