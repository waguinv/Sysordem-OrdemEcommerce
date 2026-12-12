# ADR-0020 — Preços: varejo, atacado por mínimo de peças e listas de preço

**Status:** proposta (12/12/2026) · **Faixa:** A · **Relacionadas:** ADR-0017, ADR-0018, ADR-0019, specs 02 §3, 04, 06, 07, 08, 14 · **Tarefa:** PRI-001

## Contexto
O ADR-0018 deixou o preço base de venda (varejo) na variante e reservou as tabelas de atacado para a PRI-001. A spec 07 pede um preço resolvido por uma ordem de prioridade documentada e testada, e o preço final guardado no pedido. As specs 08 e 14 exigem que o backend recalcule o preço e nunca aceite o preço enviado pela tela. O protótipo da loja (`prototipo/loja.html`) mostra a regra de atacado mais comum em moda: cada peça tem um preço de atacado, que vale para tudo quando a sacola chega a 6 peças, de quaisquer produtos. Esta ADR fixa o modelo, a ordem de prioridade e as rotas. Com isso, a faixa B monta as telas de preço e a sacola, e os pedidos (ORD-001) e o PDV usam o mesmo cálculo.

## Decisão
O responsável decidiu (12/12/2026): **atacado por mínimo de peças na sacola** e **listas personalizadas já nesta entrega**.

### Modelo
1. **Varejo** é o `price` da variante (ADR-0018). Não muda.
2. **Lista de preço** (`price_lists`) tem nome, tipo, situação (`ativa`/`inativa`) e, só no atacado, `min_quantity`. Os preços ficam em `price_list_items` (lista + variante → preço `NUMERIC(12,2)` > 0). A variante sem preço na lista cai na regra seguinte.
3. **Dois tipos de lista:**
   - `atacado`: exatamente uma por empresa, criada na primeira consulta, **inativa** e com mínimo de 6 peças. Ligá-la liga o atacado da empresa.
   - `personalizada`: quantas a empresa quiser (ex.: *Revendedor*, *Funcionário*). Só vale quando escolhida no cálculo. O vínculo com o cliente entra no **CUS-001**, que passará o `price_list_id` da lista do cliente.
4. **Nada se apaga.** A lista sai de uso com `inativa`. O pedido guarda o preço como *snapshot*, então mudar uma lista não altera pedidos antigos (spec 04, regra 10).

### Ordem de prioridade (por item)
1. **lista**: `price_list_id` informado, lista ativa e a variante tem preço nela.
2. **atacado**: lista `atacado` ativa, o pedido soma pelo menos `min_quantity` peças e a variante tem preço de atacado.
3. **varejo**: o preço da variante.

A lista personalizada vence o atacado mesmo quando o preço de atacado é menor: é um preço negociado. A prioridade é fixa nesta entrega. A spec 07 fala em prioridade *configurável*; isso fica para quando um lojista pedir.

**Contagem do mínimo:** soma as quantidades dos itens em unidades de peça (`un`, `par`, `cx`, `pct`). Itens em kg, m, l etc. não contam para o mínimo, mas recebem o preço de atacado quando ele é atingido. O cálculo devolve `counted`, `reached` e `missing`, para a sacola mostrar "faltam 2 peças para o preço de atacado".

### Cálculo
- `POST /pricing/quote` recebe itens (variante + quantidade) e, se houver, a lista. Devolve, por item, o preço de varejo, o preço aplicado, a regra usada e o total da linha. No pedido, devolve o subtotal, o subtotal de varejo, a economia e a situação do atacado. **Não grava nada.**
- Total da linha = preço × quantidade, arredondado a centavos (meio para cima), como o dinheiro do catálogo.
- Variante inativa, ou de produto inativo, não se vende: 409 `variante_inativa`.
- A loja pública (sem login) vai usar o mesmo serviço por uma rota própria, na API pública da loja (semana 3 do plano).

### Fora desta entrega
- Desconto manual limitado por permissão e margem mínima (spec 02 §3): entram com o pedido e o PDV (ORD-001), onde o desconto é aplicado.
- Quantidade mínima/múltipla por produto e conversão unidade–caixa–pacote: tarefa à parte (P0 da spec 02, ainda sem história no backlog).
- Faixas por quantidade em cada produto: o responsável escolheu o mínimo na sacola. Se um lojista pedir faixas, entram como mais uma regra nesta mesma ordem.

### Permissões
Não há permissão nova. Ver listas e calcular exige `catalogo.ver`; criar e alterar listas e preços exige `catalogo.editar` (dono e administrador, ADR-0018). O custo ao lado do preço só aparece com `custos.ver`. Toda mudança de lista e de preço entra na auditoria com o valor antes e depois.

### Rotas
| Rota | Permissão |
|---|---|
| `GET /price-lists` | `catalogo.ver` |
| `POST /price-lists` | `catalogo.editar` |
| `GET /price-lists/{id}` | `catalogo.ver` |
| `PATCH /price-lists/{id}` | `catalogo.editar` |
| `GET /price-lists/{id}/items` | `catalogo.ver` |
| `PUT /price-lists/{id}/items` (lote de até 500; `price: null` remove) | `catalogo.editar` |
| `POST /pricing/quote` | `catalogo.ver` |

A spec 06 previa `/price-rules` e `GET /products/{id}/price`. O cálculo por pedido substitui os dois, porque o atacado depende do pedido inteiro e não de um produto isolado.

## Consequências
- Um único cálculo de preço para a loja, o PDV e os pedidos, testado com as três regras.
- O atacado fica desligado até o lojista ligar e preencher os preços: a empresa que só vende no varejo não vê diferença.
- O CUS-001 só precisa guardar a lista do cliente e repassá-la ao cálculo.
- O pedido (ORD-001) chama o cálculo na confirmação e guarda `unit_price`, `rule` e `price_list_id` no item.
