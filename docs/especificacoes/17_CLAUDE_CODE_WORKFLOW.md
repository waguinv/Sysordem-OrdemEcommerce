# 17 — Fluxo de trabalho com Claude Code

## Regras de execução
1. Começar lendo `CLAUDE.md` e toda a documentação.
2. Inspecionar o repositório antes de alterar arquivos.
3. Apresentar plano e perguntas bloqueantes; não inventar requisitos.
4. Implementar em fatias verticais pequenas.
5. Antes de codificar um módulo, definir casos de uso, modelo, API, permissões e testes.
6. Fazer migração antes de depender de coluna/tabela nova.
7. Rodar lint, typecheck, testes e build após cada fatia.
8. Atualizar documentação e changelog.
9. Não usar dados reais nem segredos.
10. Não afirmar que integração funciona sem teste de sandbox/contrato.
11. Não implementar API fiscal/marketplace por suposição.
12. Criar ADR para decisões que alterem arquitetura.

## Ciclo recomendado por tarefa
- Entender: ler requisitos e código existente.
- Planejar: arquivos, riscos, migração e testes.
- Implementar: menor escopo possível.
- Verificar: testes e revisão.
- Documentar: API, decisões e instruções.
- Resumir: concluído, pendências, comandos executados.

## Não fazer
- Não gerar todos os módulos em uma única resposta.
- Não criar microsserviços prematuramente.
- Não duplicar regras no frontend.
- Não confiar no tenant_id do cliente.
- Não armazenar cartão ou token em texto puro.
- Não ignorar falhas de teste.
- Não apagar registros financeiros/fiscais para corrigir erros.
- Não inserir alíquotas fiscais fixas sem fonte oficial e vigência.
- Não usar integração não oficial sem aprovação explícita e análise de risco.
