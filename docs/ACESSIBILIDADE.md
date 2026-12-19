# Acessibilidade (A11Y-001)

Meta: WCAG 2.2 nível AA (spec 12). O app é pensado para celular primeiro.

## O que é conferido sozinho, a cada mudança (CI)

O passo **"Ponta a ponta e acessibilidade (celular)"** do CI (`apps/web/e2e`, Playwright) sobe a API de verdade e o app
web de produção, cria uma conta e uma loja novas com dados fictícios e percorre, num celular (Pixel 7), no tema claro e
no escuro:

1. criar conta e empresa;
2. comprar na loja (visitante): vitrine, produto, sacola, finalizar com retirada e pagamento combinado, página do pedido;
3. no painel: confirmar o pagamento, separar e conferir pela leitura do código, fechar o volume e entregar pelo código
   de retirada;
4. abrir o caixa, vender pelo código da peça, ver o recibo e fechar o caixa;
5. abrir as demais telas do painel e as telas de acesso.

Em cada tela visitada roda o **axe** (regras WCAG 2.1 A e AA): contraste, nomes de campos e botões, estrutura de
títulos, atributos ARIA, idioma da página e outras. Os problemas são anotados sem interromper o fluxo, e o último
teste falha se houver algum.

Para rodar à mão (com a API na porta 8000): em `apps/web`, `npm run build` e depois `npm run e2e`.

## O que a ferramenta não confere (revisão manual)

A verificação automática acha cerca de um terço dos problemas. Antes de cada lançamento grande, conferir à mão:

- [ ] **Teclado:** dá para usar cada fluxo acima só com Tab, Shift+Tab, Enter e Espaço; a ordem do foco segue a tela;
      nada prende o foco.
- [ ] **Foco visível:** o contorno verde (`:focus-visible`) aparece em todo item focado, nos dois temas.
- [ ] **Leitor de tela** (TalkBack no Android, VoiceOver no iPhone): os avisos de sucesso e erro são lidos ao
      aparecer (`role="status"` e `role="alert"`); botões só com ícone têm nome.
- [ ] **Zoom de 200%** e fonte grande do celular: nada some nem fica sobreposto; sem rolagem para os lados.
- [ ] **Alvos de toque** de pelo menos 24×24 px (WCAG 2.2), de preferência 44×44 px nos botões principais.
- [ ] **Cor não é a única pista:** situações (vencida, paga, esgotado) também têm texto.
- [ ] **Câmera e impressão:** a leitura de código pela câmera sempre tem a alternativa de digitar o código.
- [ ] **Marca da empresa:** as cores escolhidas pela loja passam pelo ajuste automático de contraste (ADR-0014).

## Problemas encontrados e corrigidos

| Data | Tela | Problema | Correção |
|---|---|---|---|
| 19/12/2026 | Todas (selo do rodapé) | Contraste baixo do código da tela | Texto com `--texto-2` |
| 19/12/2026 | Página inicial | Etiquetas "Disponível" com contraste baixo | Texto com `--texto` sobre o fundo verde claro |
| 19/12/2026 | Início do painel | Indicador "sem base de comparação" com contraste baixo | Texto com `--texto-2` |
