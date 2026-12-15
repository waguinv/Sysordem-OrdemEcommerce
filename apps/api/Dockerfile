# API SysOrdem — imagem de desenvolvimento e produção
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.14 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /app

# Dependências em camada própria (muda pouco)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev --no-editable

COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

# Nunca rodar como root
RUN useradd --create-home --uid 10001 app
USER app

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
# Sem curl na imagem slim: checagem de prontidão em Python puro.
HEALTHCHECK --interval=10s --timeout=3s --retries=6 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)"]
# Migrações NÃO rodam aqui: são etapa própria do deploy (`python -m sysordem_api.migrate upgrade`
# com API_MIGRATION_DATABASE_URL), para a API nunca ter a credencial do dono (ADR-0016).
# IP real do cliente: tratado no app (API_TRUSTED_PROXIES), por isso --no-proxy-headers aqui.
# Registro de acesso: o da API (observability.py, sem IP nem consulta), por isso --no-access-log.
CMD ["uvicorn", "sysordem_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", \
     "--no-access-log"]
