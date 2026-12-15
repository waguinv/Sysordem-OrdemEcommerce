"""Registros estruturados (SEC-001, parte B; spec 03: logs JSON).

Uma linha JSON por registro, com campos fixos. O registro de acesso é deste módulo (o do uvicorn
fica desligado): método, ROTA MODELO (`/products/{product_id}`, nunca o id), situação, tempo e
código da requisição. Ficam de fora, de propósito: IP, consulta (`?busca=...`), corpo, cabeçalhos,
usuário e qualquer dado pessoal (regra 11 do CLAUDE.md; spec 18: logs sem dados sensíveis).
"""

import json
import logging
import sys
import time
from datetime import UTC, datetime
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("sysordem_api.acesso")

# Só estes campos extras saem no JSON; qualquer outro `extra=` é ignorado (não vaza por engano).
CAMPOS = ("metodo", "rota", "status", "ms", "request_id")
LENTA_MS = 2000  # acima disso, a linha de acesso sai como aviso


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "em": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "origem": record.name,
            "msg": record.getMessage(),
        }
        for campo in CAMPOS:
            valor = getattr(record, campo, None)
            if valor is not None:
                out[campo] = valor
        if record.exc_info and record.exc_info[0] is not None:
            out["erro"] = record.exc_info[0].__name__
            out["pilha"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> None:
    """Raiz em JSON na saída padrão; os registros do uvicorn passam pela mesma raiz.
    Idempotente: pode ser chamada mais de uma vez."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True
    logging.getLogger("uvicorn.access").disabled = True  # substituído por AccessLog


def _silencioso(path: str, status: int) -> bool:
    """Checagens de saúde (a cada 10 s pelo Docker) só aparecem quando falham."""
    return (path == "/healthz" or path.startswith("/health")) and status < 400


class AccessLog:
    """Middleware ASGI: uma linha por requisição HTTP."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inicio = time.perf_counter()
        status = 500

        async def _send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            route = scope.get("route")
            rota = getattr(route, "path", None) or "(sem rota)"
            if not _silencioso(rota if route else scope.get("path", ""), status):
                ms = round((time.perf_counter() - inicio) * 1000)
                nivel = logging.WARNING if status >= 500 or ms >= LENTA_MS else logging.INFO
                log.log(
                    nivel,
                    "requisição",
                    extra={
                        "metodo": scope.get("method"),
                        "rota": rota,
                        "status": status,
                        "ms": ms,
                        "request_id": (scope.get("state") or {}).get("request_id"),
                    },
                )
