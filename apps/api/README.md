# apps/api — Núcleo SysOrdem (faixa A)

API FastAPI do monólito modular. Python 3.13, dependências com [uv](https://docs.astral.sh/uv/).

## Rodar com Docker (recomendado)
Na raiz do repositório: copie `.env.example` para `.env`, troque as senhas e rode `docker compose up --build`.
- `http://127.0.0.1:8000/health/live` — o processo está de pé.
- `http://127.0.0.1:8000/health/ready` — banco e Redis respondem (503 se algum falhar).
- `http://127.0.0.1:8000/docs` — documentação interativa.

## Rodar checagens sem Docker
```
cd apps/api
uv sync
uv run ruff check . ; uv run ruff format --check . ; uv run mypy
uv run python -m pytest -q
```
O teste de integração (Postgres + Redis reais) só roda quando `API_DATABASE_URL` e `API_REDIS_URL` estão definidos — na CI sempre roda.

> **Windows com Controle de Aplicativo Inteligente:** a política pode bloquear executáveis/DLLs não assinados
> (`pytest.exe`, driver binário do Postgres). Use `python -m pytest` e rode a API pelo Docker.

## Configuração
Para rodar a API **fora** do Docker, crie `apps/api/.env` com `API_DATABASE_URL` e `API_REDIS_URL` (o `.env` da raiz é do Compose e não tem essas variáveis).
Variáveis com prefixo `API_` (ver `src/sysordem_api/config.py`). URLs com senha são `SecretStr` e nunca vão para logs.
