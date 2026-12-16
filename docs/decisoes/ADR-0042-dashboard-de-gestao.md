# ADR-0042 — Dashboard de gestão

- **Situação:** aceita
- **Data:** 16/12/2026
- **Tarefa:** DSH-001 (API na faixa A, tela na faixa B)
- **Base:** PRD §11 (vendas por período, canal, pagamento e status; estoque e críticos; margem estimada; mais
  vendidos), spec 07 "Dashboard" (indicadores com definição explícita; margem estimada não é lucro contábil),
  spec 12 (dashboard por perfil), spec 19 §6 (indicadores de expedição).

## Contexto

O dono pediu um dashboard moderno para decidir: gestão (quanto vendeu, quanto sobrou, o que mudou), operação (o
que está parado agora) e estoque (o que vai faltar). Os números precisam bater com o que o sistema grava e respeitar
as permissões de cada papel.

## Decisão

1. **Uma rota só:** `GET /api/v1/dashboard?periodo=` (`7d`, `30d`, `90d`, `mes`, `mes_anterior`, `12m`). Todo
   número é calculado no servidor, por empresa (RLS), em horário de Brasília. Sem cache no MVP; com volume, cache
   curto no Redis por empresa e período.
2. **Definições fixas** (documentadas no próprio contrato):
   - **venda** é o pedido confirmado ou adiante, pela data de criação;
   - **faturamento bruto** é a soma dos itens antes do desconto;
   - **receita líquida gerencial** é o bruto menos os descontos; o frete fica à parte;
   - **custo** é o custo gravado no item no momento da venda;
   - **margem estimada** é a receita líquida menos o custo. Leva sempre o nome "estimada" e não é lucro contábil.
3. **Comparação com o período anterior** de mesmo tamanho em todo indicador principal (variação em %). Sem base
   (anterior zero), a variação é `null`, nunca "∞" nem 100%.
4. **Permissões:**
   - `pedidos.ver` abre o dashboard;
   - custo, margem e valor em estoque só aparecem com `custos.ver`, que só dono e administrador têm (ADR-0018);
   - o bloco de estoque só aparece com `estoque.ver`;
   - quem não tem a permissão recebe `null` nesses campos. Não há erro.
5. **Sem dado pessoal:** só totais e contagens. Nome de cliente, CPF, telefone e e-mail não saem.
6. **Gráficos** (faixa B), conforme o guia de visualização:
   - indicadores em cartões com a variação;
   - linha da receita por dia contra o período anterior, no mesmo eixo;
   - barras ordenadas para canal, forma de pagamento e produtos;
   - mapa de calor de vendas por dia da semana e hora;
   - lista de itens críticos com dias de cobertura;
   - uma tabela equivalente para cada gráfico (acessibilidade).
   - Nunca dois eixos verticais e nunca gráfico de pizza.
7. **Fora desta versão:**
   - contas a pagar e a receber e o caixa financeiro, que chegam com a FIN-001;
   - metas e previsões (PRD P2);
   - desempenho por vendedor (P1, depende de registrar o vendedor no pedido).

## Consequências

- A primeira tela do painel passa a ser o dashboard.
- Pedido sem custo gravado reduz a cobertura (`custo_cobertura_pct`); a tela avisa que a margem considera só a
  parte com custo conhecido.
- **NÃO verificado até a parte 2:** tempo de resposta com volume real. As consultas usam os índices de
  `(tenant_id, created_at)` já existentes. Se ficar lento, entra o cache do item 1.
