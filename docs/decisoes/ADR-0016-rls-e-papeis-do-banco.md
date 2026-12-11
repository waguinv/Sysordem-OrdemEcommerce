# ADR-0016 — Isolamento entre empresas com RLS e papéis separados no banco

**Status:** proposta (11/12/2026) · **Faixa:** A · **Relacionadas:** ADR-0001, specs 03 §4, 05

## Contexto
A spec 05 exige RLS em toda tabela de empresa, contexto de empresa definido por transação, limpeza do contexto quando a conexão volta ao pool e bloqueio quando não há contexto. Detalhe que decide tudo: **superusuários, papéis com `BYPASSRLS` e o dono da tabela ignoram o RLS.** Se a API conectar com o mesmo usuário que cria as tabelas, as políticas não protegem nada.

## Decisão
1. **Dois papéis no Postgres.**
   - *Dono* (migrações): cria e altera tabelas. Usado só por `python -m sysordem_api.migrate` via `API_MIGRATION_DATABASE_URL`, numa **etapa própria do deploy** (no Compose, o serviço `migrate`). O processo que atende tráfego nunca recebe essa credencial.
   - **`sysordem_app`** (API): sem superusuário, sem `BYPASSRLS`, só `SELECT/INSERT/UPDATE/DELETE`. Usado pela API via `API_DATABASE_URL`.
   - A prontidão (`/health/ready`) **falha** se a API estiver conectada como superusuário, com `BYPASSRLS` ou como dona de alguma tabela.
   - Privilégios padrão (`ALTER DEFAULT PRIVILEGES`, tabelas e sequências) valem para objetos criados **pelo papel que rodou a migração 0002**. As migrações devem rodar sempre com esse mesmo papel dono.
2. **Contexto por transação.** Após autenticar, a API grava `app.user_id` e `app.tenant_id` com `set_config(..., true)` (vale só até o fim da transação) no início de **cada** transação da requisição. Conexão devolvida ao pool não carrega contexto.
3. **Políticas.** Funções `app_user_id()` e `app_tenant_id()` leem o contexto; sem contexto devolvem `NULL` e nenhuma linha passa.
   - Tabelas de negócio: `tenant_id = app_tenant_id()` para ler e escrever, com `FORCE ROW LEVEL SECURITY`. Uma função de migração (`enable_tenant_isolation`) aplica o padrão em cada tabela nova.
   - `tenant_memberships`: o usuário **lê** os próprios vínculos em qualquer empresa (para escolher a empresa ativa), mas só **escreve** na empresa ativa.
   - `tenants`: lê a empresa ativa e as empresas em que tem vínculo; altera só a ativa; ninguém apaga pela API.
4. **Identidade é global.** `users` e `user_sessions` não têm RLS (o login acontece antes de existir empresa). A empresa ativa fica na sessão (`active_tenant_id`) e o vínculo é conferido de novo a cada requisição.
5. **`tenant_id` nunca vem do cliente** como autoridade: a troca de empresa ativa só aceita empresas em que o usuário tem vínculo (senão 404, sem revelar se existe).

## Limites (o que o RLS não resolve)
- **Isola empresas, não papéis.** Dentro da empresa ativa, quem é `equipe` passa no RLS para alterar vínculos. Permissão por papel fica na aplicação (TEN-002), com teste negativo.
- **SQL injection anula o RLS:** o papel da API pode chamar `set_config` e trocar o contexto. Consultas sempre parametrizadas.
- **`users` é global:** consultas que juntem com `users` (ex.: listar a equipe) precisam filtrar pelo vínculo.
- **Esquecer o RLS numa tabela nova** é pego por um teste que varre o catálogo: toda tabela do `public` com coluna `tenant_id` precisa de RLS, `FORCE` e política.

## Consequências
- Deploy precisa de duas URLs de banco e do papel `sysordem_app` com senha (provisionamento). A migração cria o papel sem login se ele não existir e concede os privilégios; o provisionamento define a senha com `ALTER ROLE sysordem_app LOGIN PASSWORD '...'`.
- Superadmin (console SaaS) precisará de fluxo próprio, auditado, em ADR futura.
- Cada transação faz um `set_config` extra: custo desprezível.
