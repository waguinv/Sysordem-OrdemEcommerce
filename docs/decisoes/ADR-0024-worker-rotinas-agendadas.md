# ADR-0024 — Worker: agendador simples no mesmo código da API

- **Status:** proposto (WRK-001)
- **Data:** 12/12/2026
- **Relacionados:** ADR-0001 (monólito modular), ADR-0016 (RLS), ADR-0019 (reserva de estoque), ADR-0022 (pedidos), ADR-0023 (pagamentos), `03_ARCHITECTURE.md` (workers)

## Contexto

Pedidos vencidos e reservas de estoque vencidas já são tratados quando alguém abre o pedido ou a lista (ADR-0022). Sem ninguém abrindo, porém, a reserva continua aparecendo no saldo e o Pix pendente continua valendo. A spec 03 previa um worker ("Celery ou Dramatiq; escolher um e padronizar"), mas ele ainda não existia.

Decisão do responsável (12/12/2026): **agendador simples agora**. A fila entra quando houver trabalho de fila de verdade.

## Decisões

1. **Mesmo código e mesma imagem da API**, outro processo: `python -m sysordem_api.worker`. Usa a mesma configuração (`API_DATABASE_URL`, `API_REDIS_URL`) e o mesmo papel do banco, sujeito ao RLS.
2. **Rotina a cada intervalo** (`API_WORKER_INTERVAL_S`, padrão 60 s). A primeira rotina é a de **vencimentos** (`jobs.expire_due`):
   - cancela os pedidos com prazo de pagamento vencido, o que libera a reserva e cancela o Pix pendente;
   - marca como vencidas as reservas que passaram da validade.
3. **Uma rodada por intervalo**, mesmo com vários workers no ar: `SET NX EX` no Redis. A trava não é solta no fim; ela vale até perto do próximo intervalo. As rotinas são idempotentes (`FOR UPDATE SKIP LOCKED`), então rodar de novo nunca causa estrago, só trabalho repetido.
4. **Empresa por empresa, com o RLS normal.** Para saber quais empresas existem, o worker liga `app.rotina_sistema` na transação. A política `empresas_rotina` (migração 0010) libera **só a leitura da tabela `tenants`**. Nenhuma outra tabela ganha exceção, e a liberação some com a transação.
5. **Uma empresa com erro não para as outras.** O log registra só o id da empresa, os totais e o tipo do erro, nunca dados pessoais.
6. **Fila (Dramatiq com Redis) fica para quando houver trabalho de fila** (e-mails, integrações, reprocessamento de webhooks), em ADR próprio. As rotinas daqui passam a ser agendadas por ele sem mudar `jobs.py`.

## Consequências

- Mais um serviço para subir: o `docker-compose.yml` é arquivo compartilhado, então o serviço `worker` entra em PR dedicado.
- Sem o worker no ar, nada quebra: as leituras continuam aplicando o vencimento, como antes.
- Uma rotina nova = uma função em `jobs.py` chamada pelo `worker.tick`, com teste.
