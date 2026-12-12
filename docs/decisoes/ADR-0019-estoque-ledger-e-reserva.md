# ADR-0019 — Estoque: ledger por variante, saldo transacional e reserva com validade

**Status:** proposta (11/12/2026) · **Faixa:** A · **Relacionadas:** ADR-0005, ADR-0016, ADR-0017, ADR-0018, specs 02, 04, 05, 07, 08, 14, 19 · **Tarefa:** INV-001

## Contexto
O ADR-0005 decidiu que o estoque é um livro de movimentos imutáveis, com saldo projetado que pode ser reconciliado. O ADR-0018 colocou estoque por variante (`product_variants.id`). Esta ADR fixa as tabelas, as regras de concorrência e as rotas, para a faixa B montar as telas de saldo e entrada e para os pedidos (ORD-001), o PDV e a expedição reservarem e baixarem estoque pelo mesmo serviço.

## Decisão

### Modelo
1. **Depósito.** Cada empresa tem um depósito *Principal*, criado na primeira operação. Toda tabela já leva `warehouse_id`, mas vários depósitos e transferência ficam para P1 (spec 02).
2. **Movimento é um documento com itens.** `stock_movements` guarda tipo, depósito, motivo, origem (`source_type`/`source_id`, ex.: pedido), chave de idempotência, autor e data. `stock_movement_items` guarda variante, quantidade **com sinal**, custo unitário opcional e o físico logo após o movimento. Movimento não se edita nem se apaga. Erro se corrige com **estorno**, que lança os itens de sinal trocado e liga os dois movimentos. Cada movimento é estornado uma vez só.
3. **Tipos:** `entrada` (recebimento), `saida` (perda, avaria, uso interno), `ajuste` (inventário: recebe a quantidade **contada** e o backend lança a diferença), `estorno` e `venda` (baixa de uma reserva confirmada, lançada pelos pedidos e pelo PDV). Venda não se estorna por rota manual: volta pelo cancelamento ou devolução do pedido.
4. **Saldo** (`stock_balances`, uma linha por depósito e variante) guarda só o **físico**. Ele muda na mesma transação do movimento. Uma rotina de reconciliação compara cada saldo com a soma dos itens do ledger e aponta divergências; não corrige sozinha.
5. **Reserva** (`stock_reservations` + itens) separa estoque para um carrinho, um pedido aguardando pagamento ou uma tarefa de separação. **Toda reserva vence:** quem cria informa a validade (até 7 dias); sem informar, 30 minutos. Estados: `ativa` → `confirmada` (vira movimento `venda`), `liberada` ou `vencida`. Reserva vencida deixa de contar no disponível na hora, mesmo antes da limpeza automática.
6. **Disponível = físico − reservas ativas e não vencidas.** Nenhuma operação deixa o disponível negativo: saída, ajuste para baixo, estorno de entrada e nova reserva são recusados com `saldo_insuficiente`. A decisão é do responsável (11/12/2026): **o estoque negativo fica bloqueado sempre** nesta entrega. A exceção por empresa, com permissão e auditoria (spec 02), vira tarefa à parte.
7. **Quantidade** é `NUMERIC(12,3)` (kg, m, l) e trafega como string, como o dinheiro. Em unidades contadas em peças (`un`, `par`, `cx`, `pct`), casa decimal é recusada com `quantidade_fracionada`.

### Concorrência e idempotência
- Toda operação que pode reduzir o disponível trava as linhas de saldo das variantes envolvidas (`SELECT … FOR UPDATE`, em ordem de `variant_id` para não haver impasse) e cria a linha de saldo que falta antes de travar. Duas vendas simultâneas da última peça: uma passa, a outra recebe `saldo_insuficiente` (spec 14, cenário 3).
- **Lançamento manual exige o cabeçalho `Idempotency-Key`.** A chave é única por empresa. Reenvio com a mesma chave e o mesmo conteúdo devolve o movimento original (200). A mesma chave com outro conteúdo dá 409 `chave_idempotencia_reutilizada`, comparando um hash do corpo. Reservas e baixas automáticas usam a origem (`pedido` + id) como chave.
- FKs compostas `(tenant_id, id)` para variante, depósito e movimento, como no catálogo, porque a checagem de FK ignora o RLS.

### Permissões (acrescentadas ao catálogo do ADR-0017)
| Permissão | dono | administrador | equipe |
|---|:-:|:-:|:-:|
| `estoque.ver` | ✓ | ✓ | ✓ |
| `estoque.entrada` | ✓ | ✓ | ✓ |
| `estoque.ajustar` | ✓ | ✓ | |

`estoque.ajustar` cobre saída manual, ajuste por contagem e estorno, todos com motivo obrigatório (spec 05). Enviar ou ver `unit_cost` exige `custos.ver`. A decisão é do responsável (11/12/2026): **a equipe vê o saldo e lança entrada de mercadoria**, mas não tira, não ajusta e não estorna.

### API
- `GET /stock/warehouses`, `GET /stock/balances` (uma linha por variante, inclusive sem movimento, com busca e filtros), `POST /stock/movements` (entrada, saída ou ajuste), `GET /stock/movements`, `GET /stock/movements/{id}` e `POST /stock/movements/{id}/reverse`.
- **Reservas não têm rota própria** nesta entrega. Elas são uma função do serviço de estoque que os pedidos, a loja e o PDV chamam dentro da própria transação (ORD-001). Uma rota manual só faz sentido junto com o pedido que a explica.
- Auditoria: o movimento já é o registro de quem, quando, o quê e por quê. Ajuste e estorno também entram no `audit_log` (`estoque.ajustado`, `estoque.estornado`), porque são correções sensíveis.

## Consequências
- O histórico é confiável e reproduzível: o saldo de qualquer variante é a soma dos seus itens.
- Pedidos, PDV e expedição dependem do serviço de estoque e não escrevem nas tabelas diretamente.
- Travar linhas de saldo serializa vendas da mesma variante. É o comportamento desejado, mas uma variante muito disputada (lançamento) vai ter fila. Medir antes de otimizar.
- Custo médio e valorização do estoque ficam fora: o custo da entrada é guardado no movimento para uma política futura (spec 02, compras).

## Fora desta entrega
Estoque negativo por exceção, vários depósitos e transferência, lotes e validade, estoque mínimo, contagem cega por coletor e custo médio.
