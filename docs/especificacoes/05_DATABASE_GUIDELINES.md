# 05 — Banco de dados e migrações

## Regras obrigatórias
- PostgreSQL como fonte principal de verdade.
- SQLAlchemy 2 + Alembic (ou stack equivalente aprovada antes de iniciar).
- Migrações versionadas, revisadas e reversíveis quando possível.
- Nunca editar schema de produção manualmente.
- Não usar SQLite como substituto dos testes de PostgreSQL para recursos críticos de concorrência/RLS.
- `NUMERIC(precision, scale)` para valores monetários e quantidades.
- `TIMESTAMPTZ` para instantes.
- Chaves estrangeiras e constraints para integridade.
- Índices conforme consultas reais; medir antes de otimizar.
- Paginação obrigatória em listas grandes.

## Multi-tenant e RLS
1. Definir tenant no contexto transacional após autenticação.
2. Configurar política RLS para SELECT/INSERT/UPDATE/DELETE em tabelas tenant-scoped.
3. Garantir que conexão reutilizada pelo pool limpe contexto ao fim da transação.
4. Bloquear acesso quando contexto tenant estiver ausente.
5. Criar testes negativos entre dois tenants.
6. Não permitir que usuário altere o próprio tenant por payload.

## Integridade de estoque
- Atualização de saldo e criação de movimento na mesma transação.
- Idempotency key para operações originadas de eventos externos.
- Concorrência tratada com lock/atomic update e retry controlado.
- Rotina de reconciliação entre saldo projetado e ledger.
- Ajustes exigem motivo e permissão.

## Backups
- Backup automático diário no mínimo, com retenção definida por política.
- Backup criptografado e fora do host principal.
- Teste periódico de restauração.
- Definir RPO/RTO por plano e capacidade real.
