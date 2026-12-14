# ADR-0035 — PDV: caixa e venda rápida com maquininha separada

- **Status:** proposto (POS-001)
- **Data:** 14/12/2026
- **Relacionados:** ADR-0010 (maquininha: registro manual agora), ADR-0019 (estoque), ADR-0022 (pedidos e estados), ADR-0030 (separação), `02_PRD_REQUIREMENTS.md` §4, `07_MODULE_SPECIFICATIONS.md` (Vendas e PDV)

## Contexto

O balcão precisa vender rápido: ler o código, somar, receber em uma ou mais formas e entregar a peça na hora. O PRD pede caixa com abertura, fechamento, sangria e suprimento (P0) e recibo não fiscal. A maquininha continua separada (ADR-0010): o operador cobra nela e registra no sistema a forma, e opcionalmente o NSU e a autorização. Pedido, preço, desconto e estoque já existem (ADR-0022); o PDV os reaproveita, sem regra paralela.

## Decisões

### 1. Um caixa por empresa no MVP

- **Abrir** informa o troco inicial (dinheiro na gaveta). Só pode haver **um caixa aberto por empresa** (índice único parcial); abrir de novo responde 409 `caixa_ja_aberto`. Vários caixas, turnos e operadores separados ficam para o P1 (`02_PRD` §1 e §4).
- O caixa tem **número sequencial por empresa**, para falar "caixa 12".
- Quem tem `caixa.operar` (todos os papéis) abre, vende, lança sangria e suprimento e fecha.

### 2. Movimentos do caixa: só se acrescentam

Tabela de movimentos, nunca apagados nem editados (regra 9):

| Tipo | Efeito no dinheiro esperado | Origem |
|---|---|---|
| `venda` | + valor recebido na forma | venda do PDV |
| `estorno` | − valor da venda estornada | cancelamento da venda com o caixa aberto |
| `suprimento` | + | dinheiro colocado na gaveta (motivo obrigatório) |
| `sangria` | − | dinheiro retirado da gaveta (motivo obrigatório) |

Sangria e suprimento exigem `Idempotency-Key` (duplo clique não lança duas vezes). Sangria maior que o dinheiro esperado na gaveta é recusada (409 `sangria_maior_que_o_caixa`).

### 3. Venda rápida

`POST /pos/sales` (com `Idempotency-Key`), numa transação só:
1. cria o pedido com canal `balcao` e entrega `retirada`, com os mesmos preços, limites de desconto e conferência de custo do ADR-0022;
2. fecha (reserva) e **confirma** (baixa do estoque, movimento `venda`);
3. marca o pedido como `entregue` (o cliente leva a peça) — a tarefa de separação criada pela confirmação fecha junto (ADR-0030);
4. grava um movimento `venda` por forma de pagamento no caixa aberto.

Sem caixa aberto: 409 `caixa_fechado`. Qualquer erro desfaz tudo (nada de pedido pela metade).

### 4. Pagamentos da venda

- Até **5 formas** na mesma venda: `dinheiro`, `pix`, `cartao_debito`, `cartao_credito`, `outro`; no máximo uma linha de dinheiro.
- Em **dinheiro** o operador informa o **valor entregue pelo cliente**; o backend calcula o **troco**. As outras formas somadas não podem passar do total (409 `pagamento_maior_que_o_total`); faltando valor, 409 `pagamento_incompleto` com o total certo nos detalhes.
- Cartão: NSU e autorização **opcionais** (ADR-0010); crédito leva parcelas (1 a 12, informativo: quem parcela é a maquininha).
- O pedido guarda a forma (`payment_method`); com mais de uma, `misto`. O detalhe por forma fica nos movimentos do caixa e sai no recibo.
- O total é sempre calculado no backend (regra 10); o frontend nunca envia o total.

### 5. Cancelar venda do PDV

O ADR-0022 não cancela pedido `entregue`; devolução e troca são P1. Exceção controlada para o erro de balcão:
- **enquanto o caixa da venda estiver aberto**, quem tem `pedidos.cancelar` (dono e administrador) cancela a venda com motivo: estorno no estoque (movimento `estorno` do ledger), evento `entregue → cancelado`, movimentos `estorno` no caixa por forma, auditoria;
- caixa já fechado: 409 `caixa_da_venda_fechado` (vira devolução, P1).
Só vale para vendas feitas pelo PDV; pedido comum continua com a regra do ADR-0022.

### 6. Fechamento com conferência (fechamento cego)

- **Fechar** informa o **dinheiro contado** na gaveta e uma observação opcional. O backend calcula o esperado (troco inicial + vendas em dinheiro − troco dado − estornos em dinheiro + suprimentos − sangrias) e grava a **diferença** (sobra ou falta).
- Quem tem **`caixa.conferir`** (dono e administrador) vê o esperado por forma, a diferença e o histórico de caixas. A **equipe fecha sem ver o esperado** (fechamento cego), prática comum contra ajuste do valor contado.
- Fechar diz **qual caixa** está sendo fechado (o que o operador viu aberto): fechar de novo, por reenvio, devolve o mesmo caixa fechado. Depois de fechado, nada muda.

### 7. Recibo não fiscal

`GET /pos/sales/{order_id}` devolve o pedido, as formas, o troco e o caixa — dados para o recibo, que o frontend monta com a marca da empresa. Não é documento fiscal (fiscal fica para depois do MVP).

### 8. Permissões

| Permissão | Dono | Administrador | Equipe |
|---|:-:|:-:|:-:|
| `caixa.operar` (abrir, vender, sangria, suprimento, fechar) | ✔ | ✔ | ✔ |
| `caixa.conferir` (esperado, diferença, histórico) | ✔ | ✔ | |
| `pedidos.cancelar` (cancelar venda com o caixa aberto) | ✔ | ✔ | |

Desconto acima do limite e venda abaixo do custo seguem `pedidos.desconto` e `pedidos.abaixo_custo` (ADR-0022).

### 9. Auditoria

`caixa.aberto`, `caixa.movimento` (sangria e suprimento), `caixa.fechado` (com a diferença) e `caixa.venda_cancelada`; a venda em si já audita como pedido (criado, fechado, confirmado, avançado).

### 10. Fora deste ADR

Integração com a maquininha (`PosTerminalProvider`, POS-003), vários caixas e turnos, devolução e troca, modo offline (P1), emissão fiscal, impressão (frontend).

## Consequências

- O PDV reaproveita pedido, preço e estoque: uma venda do balcão aparece nos pedidos, no estoque e nos relatórios como qualquer outra.
- Um caixa por empresa serializa as vendas do PDV (cada venda trava o caixa): simples e suficiente para MEI e pequena loja; vários caixas entram com o P1.
- A diferença de caixa fica registrada, não corrigida: conferência e ajuste no financeiro (FIN-001).
