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

## Banco e migrações
- Migrações (Alembic) ficam em `src/sysordem_api/migrations/versions/` — **só a faixa A cria**, em sequência.
- O serviço `migrate` do Compose aplica as migrações antes da API subir. Manualmente: `uv run python -m sysordem_api.migrate upgrade`.
- Nova migração: `uv run python -m sysordem_api.migrate revision -m "descricao"` (revise o arquivo gerado).

## Empresas e isolamento (ADR-0016)
- **Dois usuários no Postgres.** As migrações rodam como dono das tabelas (`API_MIGRATION_DATABASE_URL`). A API roda como `sysordem_app` (`API_DATABASE_URL`), sem superusuário e sem `BYPASSRLS`. O `/health/ready` falha (`rls: falhou`) se a API conectar com um usuário que ignora o RLS.
- **Migrações em etapa própria.** No Compose, o serviço `migrate` roda antes da API e só ele recebe a credencial do dono. Em staging/produção, faça o mesmo: um passo de deploy separado.
- **Banco criado antes da TEN-001** (volume antigo) ou **produção**: o papel `sysordem_app` nasce sem login. Defina a senha uma vez, como dono:
  `docker compose exec postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "ALTER ROLE sysordem_app LOGIN PASSWORD '<APP_DB_PASSWORD>'"`
  (ambiente local descartável: `docker compose down -v` recria tudo). Sem isso, a API fica *unhealthy*.
- **Toda tabela nova com `tenant_id`** chama `enable_tenant_isolation("tabela")` (de `sysordem_api.migrations.rls`) na migração, e ganha teste de acesso cruzado.
- **Rotas de negócio** dependem de `TenantDep` (`sysordem_api.tenants.deps`): exige sessão, empresa ativa e vínculo vigente, e liga o contexto do RLS para a requisição. Sem empresa ativa: 409 `sem_empresa_ativa`.
- Fluxo: `POST /api/v1/tenants` cria a empresa (o usuário vira dono e ela fica ativa); `GET /api/v1/me/tenants` lista; `PUT /api/v1/auth/active-tenant` troca a ativa.

## Papéis e permissões (ADR-0017)
- Papéis fixos por empresa: `dono`, `administrador`, `equipe`. O que cada um pode fazer está em `src/sysordem_api/tenants/permissions.py`.
- **Rota que exige permissão** declara a dependência: `ctx: Annotated[TenantContext, Depends(require_permission(Permission.X))]` (de `sysordem_api.tenants.deps`). Sem a permissão: 403 `sem_permissao`.
- **Permissão nova** entra no catálogo no mesmo PR das rotas que a usam, com teste negativo para o papel que não a tem.
- Regras de membros (`/api/v1/tenant/members`): só dono mexe em dono; a empresa nunca fica sem dono (409 `ultimo_dono`); qualquer membro pode sair.
- `GET /api/v1/me/permissions` serve só para a interface esconder opções; o backend confere de novo em cada rota.

## Auditoria (AUD-001)
- Tabela `audit_log`, **somente inclusão**: o papel da API só tem `SELECT` e `INSERT`, e um gatilho recusa `UPDATE`/`DELETE` de qualquer papel. Correção se faz com um novo registro, nunca editando o antigo (regra 9 do `CLAUDE.md`).
- Isolada por empresa com RLS, como as demais tabelas de negócio.
- **Como registrar:** `audit.record(db, tenant_id=..., actor=ctx.actor, action=AuditAction.X, entity_type=..., entity_id=..., changes=...)` (de `sysordem_api.audit.service`) **antes do commit da própria operação**. Se a operação voltar atrás, o registro volta junto.
- Cada registro guarda ator (`actor_user_id`), data (`occurred_at`), origem (`origin`: api, cli ou worker), `request_id` da requisição e, quando houver, o motivo (`reason`).
- `changes` leva só identificadores e valores de negócio (ex.: papel antes/depois). **Nunca** e-mail, nome de pessoa, senha ou token.
- Ação nova: acrescente em `AuditAction`, no formato `<entidade>.<fato no particípio>` (ex.: `estoque.ajustado`).
- Hoje são auditados: empresa criada e renomeada; papel de membro alterado; membro removido; membro saiu.

## Catálogo (CAT-001, ADR-0018)
- Tabelas: `catalog_attributes`, `catalog_attribute_values`, `catalog_categories`, `products`, `product_attributes`, `product_variants`, `product_variant_values` — todas com RLS.
- **FKs compostas `(tenant_id, id)`:** a checagem de FK do Postgres ignora o RLS; só a FK composta impede uma variante de apontar para valor ou categoria de outra empresa. Tabela nova que referencia o catálogo deve seguir o mesmo padrão.
- **Todo produto tem ao menos uma variante.** Estoque, preço e código de barras sempre por `product_variants.id`.
- **Código do produto** sequencial por empresa (trava a linha da empresa ao criar). **SKU** automático `<código>-<valor>-<valor>`; se já existir, ganha `-2`, `-3`…
- **Modelos de segmento** em `src/sysordem_api/catalog/templates.py`; aplicar copia para a empresa e é repetível.
- **Dinheiro** entra e sai como string decimal (`"59.90"`); número JSON é recusado com 422.
- Permissões: `catalogo.ver` (todos), `catalogo.editar` e `custos.ver` (dono e administrador). Sem `custos.ver`, `cost` vem `null`.
- Auditados: produto criado/alterado, variantes criadas, variante alterada (preço, custo, SKU, código de barras, situação).

## Login (ADR-0015)
- Criar o primeiro usuário (a senha é pedida no terminal, mínimo 10 caracteres):
  `docker compose exec api python -m sysordem_api.cli criar-usuario --email voce@exemplo.com --nome "Seu Nome"`
- Entrar: `POST /api/v1/auth/login` com o cabeçalho `X-Requested-With: sysordem`. A sessão fica num cookie HttpOnly.
- No Compose local o cookie não usa `Secure` (não há HTTPS); staging e produção recusam essa configuração.

## Configuração
Para rodar a API **fora** do Docker, crie `apps/api/.env` com `API_DATABASE_URL` e `API_REDIS_URL` (o `.env` da raiz é do Compose e não tem essas variáveis).
Variáveis com prefixo `API_` (ver `src/sysordem_api/config.py`). URLs com senha são `SecretStr` e nunca vão para logs.
