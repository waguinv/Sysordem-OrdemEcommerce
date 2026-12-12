# ADR-0022 — Pedidos: orçamento, fechamento com reserva e estados

- **Status:** proposto (ORD-001)
- **Data:** 12/12/2026
- **Relacionados:** ADR-0019 (estoque: ledger e reserva), ADR-0020 (preços), ADR-0021 (clientes), `04_DOMAIN_MODEL.md` (Pedidos), `19_EXPEDICAO_SPEC.md`

## Contexto

O pedido é o centro do MVP: a loja (WEB-001), o pagamento (PAY-001), o WhatsApp (MSG-001), a expedição (FUL-001), o PDV (POS-001) e o financeiro (FIN-001) dependem dele. As regras inegociáveis que pesam aqui: backend é autoridade de preço, desconto, permissão e saldo (regra 10); estoque com reserva e idempotência (regra 8); nada financeiro se apaga, corrige-se por evento (regra 9).

## Decisões

### 1. Orçamento e fechamento

O pedido nasce como **`rascunho`** (orçamento) ou já **fechado** (`close: true`).

- **Rascunho:** itens, cliente, desconto e entrega editáveis; **sem reserva**; preços recalculados a cada leitura (preço de hoje). Serve para orçamento de atacado e para montar a venda no balcão.
- **Fechar** (`rascunho → aguardando_pagamento`), numa transação só:
  1. calcula o preço de cada item pelo serviço de preços (lista do cliente → atacado → varejo, ADR-0020);
  2. aplica desconto e confere os limites (seção 3);
  3. **copia** para o pedido: SKU, nome, grade, unidade, preço base, preço aplicado, regra, cliente (nome, documento, contato) e endereço — o pedido não muda se o cadastro mudar depois (`04_DOMAIN_MODEL`, regra 10);
  4. reserva o estoque com `source_type = "pedido"` e o prazo do canal.
- Depois de fechado, itens e valores **não mudam**. Errou? Cancela e faz outro (o histórico fica).

### 2. Estados

```
rascunho ─fechar─► aguardando_pagamento ─confirmar─► confirmado ─► em_separacao ─► embalado ─► despachado ─► entregue
    │                     │                              │              │             │
    └────── cancelar ─────┴── prazo vencido ─────────────┴──────────────┴─────────────┴──► cancelado
```

- **Retirada** pode ir de `confirmado` ou `embalado` direto para `entregue` (balcão).
- Só para a frente. `despachado` e `entregue` não cancelam (devolução é P1: `returned`/`partially_returned` do modelo de domínio ficam para depois).
- As transições vivem num módulo puro (`orders/states.py`) com testes; o serviço e, depois, a expedição (FUL-001) usam a mesma regra.
- Todo passo grava um evento (`de`, `para`, quem, quando, motivo) — o histórico do pedido — e entra na auditoria.
- Nomes em português, como no resto da API; mapeiam um a um para os estados indicativos do `04_DOMAIN_MODEL` (`draft`, `pending_payment`, `confirmed`, `picking`, `packed`, `dispatched`, `delivered`, `cancelled`).

### 3. Prazo de pagamento (decisão do responsável)

| Canal | Prazo padrão | Configurável |
|---|---|---|
| Loja (Pix/cartão) | **30 min** | 5 min a 7 dias |
| Balcão, WhatsApp, manual | **24 h** | 5 min a 7 dias |

O limite de 7 dias vem da reserva (ADR-0019). Vencido o prazo, o pedido é **cancelado pelo sistema** (evento sem usuário, motivo "prazo de pagamento vencido") e a reserva é liberada. A regra é determinística: qualquer acesso ao pedido (ler, listar, confirmar, cancelar) aplica o vencimento antes; confirmar depois do prazo responde 409 `pedido_vencido`. Há também uma função de limpeza que o worker roda a cada minuto, junto com o `expire_due` do estoque (ADR-0024). Pagamento online que chegar depois do cancelamento é tratado no PAY-001 (devolução ao cliente).

### 4. Desconto e custo (decisão do responsável)

- Desconto no **pedido todo**, percentual ou em reais. Desconto por item fica para depois.
- **Equipe:** dá desconto até o limite da empresa (**padrão 10%**, configurável). Acima disso: `pedidos.desconto` (dono e administrador). O limite é conferido sobre o percentual efetivo (desconto ÷ subtotal), também quando o desconto vem em reais.
- **Abaixo do custo:** se o total líquido dos itens (subtotal − desconto, sem frete) ficar abaixo da soma dos custos cadastrados, fechar exige `pedidos.abaixo_custo` — **só o dono**. Itens sem custo cadastrado não entram na conta.
- Desconto maior que o subtotal é recusado. Preço de lista/atacado não conta como desconto.
- Os limites são conferidos **ao fechar** (no rascunho o desconto é só uma intenção).

### 5. Confirmação de pagamento

`aguardando_pagamento → confirmado` **baixa a reserva** (movimento `venda`, ADR-0019) e grava a forma de pagamento. Pelo painel, `pedidos.confirmar` (todos os papéis: a equipe recebe dinheiro e Pix no balcão). O webhook do PSP (PAY-001) vai chamar o mesmo serviço. Confirmar de novo devolve o pedido.

### 6. Cancelamento

Só `pedidos.cancelar` (dono e administrador), sempre com motivo.
- Antes da venda (`rascunho`, `aguardando_pagamento`): libera a reserva.
- Depois (`confirmado`, `em_separacao`, `embalado`): **estorno** da venda no ledger (movimento `estorno`), nunca apagar. A devolução do dinheiro fica fora até o PAY-001.

### 7. Número e idempotência

- **Número sequencial por empresa** (1, 2, 3…), para falar no balcão e no WhatsApp; o id continua UUID.
- `POST /orders` exige `Idempotency-Key`: reenvio com a mesma chave devolve o pedido original (200); a mesma chave com outro corpo → 409. Cobre o duplo clique e a rede ruim no celular (cenário 4 da `14_TEST_STRATEGY`). As outras ações são idempotentes pelo estado (fechar, confirmar, cancelar de novo devolve o pedido).

### 8. Permissões

| Permissão | Dono | Administrador | Equipe |
|---|:-:|:-:|:-:|
| `pedidos.ver`, `pedidos.criar`, `pedidos.confirmar`, `pedidos.expedir` | ✔ | ✔ | ✔ |
| `pedidos.desconto` (acima do limite), `pedidos.cancelar` | ✔ | ✔ | |
| `pedidos.abaixo_custo` | ✔ | | |

### 9. Fora deste ADR

Pedido da loja (rota pública, WEB-001/PAY-001), pagamento parcial/múltiplo (`POST /orders/{id}/payments`), devolução e troca (P1), desconto por item, frete calculado (SHP-001), tarefas de separação (FUL-001), impostos e documento fiscal (pós-MVP).

## Consequências

- O pedido guarda cópias: cresce em espaço, mas mostra sempre o que foi vendido, mesmo após mudança de preço ou de cadastro (na anonimização a cópia pessoal é apagada — ver dúvida abaixo).
- Em rascunho, a cópia do cliente e do endereço é feita a cada alteração; ao fechar, a do cliente é refeita (o endereço fica como foi escolhido, porque os endereços do cadastro mudam de id ao serem editados). O preço é recalculado a cada leitura.
- Fechar trava linhas de saldo (reserva) e o contador do número; concorrência coberta pelos testes do estoque e por um teste de fechamento concorrente.

## Dúvida para validação profissional

- **Anonimização x pedido:** ao anonimizar um cliente (ADR-0021), o pedido mantém nome/documento copiados? **Implementado, até validação:** a anonimização apaga a cópia pessoal (nome vira "Cliente anonimizado"; documento, contatos e endereço somem) e mantém valores e itens; é recusada (409 `cliente_com_pedido_em_andamento`) enquanto houver pedido entre fechado e despachado, para não perder o endereço de uma entrega em curso. Quando houver obrigação legal de guarda (fiscal, depois do MVP), a regra muda. Validar com o jurídico/contador.
