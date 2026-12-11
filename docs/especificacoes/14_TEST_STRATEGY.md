# 14 — Estratégia de testes

## Pirâmide
- Unitários: regras de preço, estoque, impostos/configuração, transições de pedido, entitlement.
- Integração: PostgreSQL real, RLS, Redis, storage e workers.
- Contrato: PSP, fiscal e marketplaces com mocks fiéis e sandbox quando disponível.
- E2E: onboarding, primeira venda, checkout, compra/recebimento, fechamento de caixa.
- Segurança: isolamento tenant, RBAC, OWASP, upload e webhook.
- Carga: endpoints críticos, checkout, PDV e filas.

## Cenários obrigatórios
1. Tenant A não acessa qualquer registro de tenant B.
2. Usuário sem permissão não aplica desconto/cancela venda.
3. Duas vendas concorrentes não vendem acima do estoque reservado.
4. Reenvio de webhook não duplica pedido ou pagamento.
5. Timeout de provedor fiscal não gera documento duplicado.
6. Preço no checkout é recalculado no servidor.
7. Pedido de marketplace é importado uma única vez.
8. Mudança de plano atualiza entitlements sem deploy.
9. Loja virtual tem a mesma estrutura-base em todos os planos.
10. PDV offline sincroniza sem duplicar operações e apresenta conflitos.
11. Movimento de estoque estornado mantém histórico.
12. Backup pode ser restaurado em ambiente isolado.

## Qualidade
- Cobertura não é único critério; testar riscos e fluxos de negócio.
- Cada bug corrigido deve ganhar teste de regressão.
- Não ignorar teste falho para concluir tarefa.
- Não usar dados pessoais reais em testes.
- Testes fiscais devem usar homologação/dados autorizados.
