# ADR-0016 — Isolamento entre empresas com RLS e papéis separados no banco

**Status:** proposta (11/12/2026) · **Faixa:** A · **Relacionadas:** ADR-0001, specs 03 §4, 05

## Contexto
A spec 05 exige RLS em toda tabela de empresa, contexto de empresa definido por transação, limpeza do contexto quando a conexão volta ao pool e bloqueio quando não há contexto. Detalhe que decide tudo: **superusuários, papéis com `BYPASSRLS` e o dono da tabela ignoram o RLS.** Se a API conectar com o mesmo usuário que cria as tabelas, as políticas não protegem nada.

## Decisão
1. **Dois papéis no Postgres.**
   - *Dono* (migrações): cria e altera tabelas. Usado só por `python -m sysordem_api.migrate` via `API_MIGRATION_DATABASE_URL`.
   - **`sysordem_app`** (API): sem superusuário, sem `BYPASSRLS`, só `SELECT/INSERT/UPDATE/DELETE`. Usado pela API via `API_DATABASE_URL`.
   - A prontidão (`/health/ready`) **falha** se a API estiver conectada como superusuário ou com `BYPASSRLS`.
2. **Contexto por transação.** Após autenticar, a API grava `app.user_id` e `app.tenant_id` com `set_config(..., true)` (vale só até o fim da transação) no início de **cada** transação da requisição. Conexão devolvida ao pool não carrega contexto.
3. **Políticas.** Funções `app_user_id()` e `app_tenant_id()` leem o contexto; sem contexto devolvem `NULL` e nenhuma linha passa.
   - Tabelas de negócio: `tenant_id = app_tenant_id()` para ler e escrever, com `FORCE ROW LEVEL SECURITY`. Uma função de migração (`enable_tenant_isolation`) aplica o padrão em cada tabela nova.
   - `tenant_memberships`: o usuário **lê** os próprios vínculos em qualquer empresa (para escolher a empresa ativa), mas só **escreve** na empresa ativa.
   - `tenants`: lê a empresa ativa e as empresas em que tem vínculo; altera só a ativa; ninguém apaga pela API.
4. **Identidade é global.** `users` e `user_sessions` não têm RLS (o login acontece antes de existir empresa). A empresa ativa fica na sessão (`active_tenant_id`) e o vínculo é conferido de novo a cada requisição.
5. **`tenant_id` nunca vem do cliente** como autoridade: a troca de empresa ativa só aceita empresas em que o usuário tem vínculo (senão 404, sem revelar se existe).

## Consequências
- Deploy precisa de duas URLs de banco e do papel `sysordem_app` com senha (provisionamento). A migração cria o papel sem login se ele não existir e concede os privilégios.
- Superadmin (console SaaS) precisará de fluxo próprio, auditado, em ADR futura.
- Cada transação faz um `set_config` extra: custo desprezível.
