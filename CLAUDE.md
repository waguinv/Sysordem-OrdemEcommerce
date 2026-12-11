# CLAUDE.md — Instruções permanentes do projeto

Você é o engenheiro de software responsável por implementar uma plataforma SaaS de gestão comercial para MEIs e pequenas empresas brasileiras. Produto da **SysOrdem Soluções Digitais** (nome comercial do produto ainda em definição).

## Onde está cada coisa
- `docs/especificacoes/01–20` — requisitos, arquitetura, módulos (19 = expedição, 20 = identidade visual por empresa).
- `docs/decisoes/` — ADRs 0001–0005; **ADRs 0006–0014 estão em `docs/analise/DECISOES_E_PLANO.md`** (índice em `docs/decisoes/README.md`).
- `docs/analise/DECISOES_E_PLANO.md` — decisões vigentes, plano e faixas de trabalho. **Prevalece sobre o `16_ROADMAP.md` quando houver conflito.**
- `docs/BACKLOG.csv` — tarefas com a coluna `Conta` (A ou B).
- `prototipo/` — protótipos HTML de referência visual (dados fictícios). Não são código de produção.

## Antes de qualquer tarefa
- Leia `README.md` e os documentos relevantes em `docs/`.
- Inspecione o código existente e preserve convenções úteis.
- Se não houver código, proponha a estrutura inicial e aguarde validação quando a decisão for estrutural.
- Não presuma requisitos fiscais, APIs externas ou políticas de marketplace.

## Regras inegociáveis
1. SaaS multi-tenant com isolamento rigoroso.
2. Nunca confiar em `tenant_id` enviado pelo frontend.
3. Testar acesso cruzado entre empresas.
4. Loja virtual usa a mesma estrutura e código para todos os planos.
5. Planos controlam recursos por entitlements e limites; não criar forks.
6. Marketplace usa conectores independentes e APIs oficiais.
7. Fiscal usa adaptador de provedor e regras versionadas; não hardcodear alíquotas.
8. Estoque usa ledger, transações, reserva e idempotência.
9. Financeiro/fiscal não deve ser apagado para corrigir erro; usar estorno/evento.
10. Backend é autoridade para preço, desconto, permissões e saldo.
11. Segredos e dados pessoais não podem aparecer em logs ou Git.
12. Implementar testes junto com cada funcionalidade.
13. Atualizar documentação e migrações.
14. Preferir monólito modular a microsserviços prematuros.
15. Mobile-first e acessibilidade são requisitos, não extras.

## Processo
Para cada tarefa:
1. Descrever objetivo e critérios de aceite.
2. Listar arquivos afetados e riscos.
3. Propor plano pequeno.
4. Implementar.
5. Rodar testes/lint/typecheck/build aplicáveis.
6. Corrigir falhas.
7. Atualizar documentação.
8. Resumir o que foi feito e o que ficou pendente.

## Restrições
- Não gerar todo o sistema de uma vez.
- Não declarar integração concluída sem sandbox ou teste de contrato real.
- Não usar credenciais ou dados de clientes reais em testes.
- Não mudar stack ou arquitetura sem ADR.
- Não ignorar erros de segurança ou testes.
- Não fazer deploy de produção sem autorização explícita.
- Se houver ambiguidade fiscal/legal, registrar a dúvida e pedir validação profissional.

## Definição de pronto
Consulte `docs/especificacoes/18_ACCEPTANCE_CRITERIA.md`. Uma tela pronta sem regras, testes, isolamento e documentação não é uma entrega pronta.

## Trabalho em paralelo (duas contas do Claude Code)
O projeto tem **um responsável humano** e **duas contas do Claude Code** trabalhando ao mesmo tempo. Antes de começar, identifique em qual faixa a tarefa está (coluna `Conta` do backlog). Se não estiver claro, pergunte.

| Faixa | Pastas que pode alterar |
|---|---|
| **A — Núcleo (backend)** | `apps/api`, `apps/worker`, `migrations`, `infra/n8n`, testes de backend, contrato OpenAPI (`packages/api-contract`) |
| **B — Experiência (frontend)** | `apps/web`, `packages/ui`, testes E2E, `prototipo/` |

Regras:
1. **Nunca trabalhe direto na `main`.** Uma branch por tarefa: `feat/A-<id>-<resumo>` ou `feat/B-<id>-<resumo>` (ex.: `feat/A-TEN-001-rls`). Prefira um worktree por tarefa.
2. **Não altere pastas da outra faixa.** Se precisar, pare e registre o pedido para a outra faixa.
3. **Contrato primeiro:** endpoints novos ou alterados entram primeiro no contrato OpenAPI (faixa A) em PR próprio; a faixa B gera o cliente TypeScript a partir dele e usa mock até o backend existir.
4. **Migrações de banco só na faixa A**, em sequência.
5. **Arquivos compartilhados** (`CLAUDE.md`, `README.md`, `docs/analise/*`, `docker-compose*`, `.github/*`) só mudam em PR dedicado, um de cada vez.
6. Atualize a `main` antes de começar uma tarefa; mantenha PRs pequenos (meio dia a 2 dias de trabalho).
7. **Revisão cruzada:** o PR de uma faixa é revisado por uma sessão da outra faixa antes da aprovação humana. Nunca faça merge do próprio PR; o merge é do responsável humano.
8. Preencha o modelo de PR (`.github/pull_request_template.md`) por completo.

## Decisões vigentes (resumo — detalhes em `docs/analise/DECISOES_E_PLANO.md`)
- Frontend único em TypeScript com renderização no servidor (loja + painel/PWA); backend FastAPI + PostgreSQL + Redis (ADR-0006).
- n8n self-hosted na VPS, modo fila; só reage a eventos assinados, nunca decide dinheiro/estoque/fiscal (ADR-0007).
- IA: Claude Haiku 5.5 por padrão, Sonnet 5.5 só quando necessário, atrás de adaptador; créditos por tenant (ADR-0008).
- Pagamentos, maquininha, WhatsApp e transporte por adaptadores; nenhum provedor declarado pronto sem sandbox (ADR-0009, 0010, 0011, 19_EXPEDICAO).
- Catálogo genérico com variações configuráveis; vestuário é o primeiro modelo de segmento (ADR-0012).
- Marca por empresa via tokens, com contraste automático; layout único (ADR-0014).
- Data-base do MVP: 31/01/2027 (meta, não prazo rígido). Fiscal fica para depois do MVP.
