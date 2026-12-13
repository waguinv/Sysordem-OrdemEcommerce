# ADR-0030: Expedição, parte 1: tarefa de separação automática, faltas, conferência e volumes

- **Status:** proposto (FUL-001, parte A)
- **Data:** 13/12/2026
- **Relacionados:** `19_EXPEDICAO_SPEC.md` (ADR-0013), ADR-0022 (pedidos), ADR-0019 (estoque), ADR-0026 (código interno)

## Contexto

A FUL-001 pede tarefas de separação automáticas, divergências, conferência e romaneio. Para entregar em pedaços
pequenos, ela foi dividida:

- **Parte A (este ADR):** tarefa automática, separação por leitura, faltas com decisão do gestor, conferência por
  leitura e volumes. O pedido anda sozinho de `confirmado` para `em_separacao` e `embalado`.
- **Parte B (próximo ADR):** romaneio de despacho (leitura dos volumes por transportadora/entregador) e código de
  retirada.

## Decisões

### 1. Uma tarefa por pedido, criada na confirmação
- Confirmar o pedido (à mão, pelo Pix ou pelo cartão) cria a tarefa **na mesma transação**. Uma por pedido (índice
  único): webhook repetido não duplica (o pedido já confirmado não confirma de novo).
- A tarefa copia as linhas do pedido (variante e quantidade) e guarda, por linha, quanto foi **separado**,
  **conferido** e quanto **faltou**.
- Estados: `a_separar → separando → a_conferir → conferindo → embalado`, com `com_falta` (aguardando decisão) depois
  da separação e `cancelado` a qualquer momento antes de `embalado`.
- Pedidos já confirmados antes desta versão não ganham tarefa (o sistema ainda não está em produção).

### 2. Fila
`GET /fulfillment/tasks` lista as tarefas abertas na ordem de prioridade: **retirada primeiro**, depois a confirmação
mais antiga. Filtro por etapa (`separar`, `conferir`, `decidir`). Prazo de postagem e entrega no mesmo dia entram
quando houver frete (SHP-001).

### 3. Uma pessoa por vez
- "Começar a separar" e "Começar a conferir" atribuem a tarefa a quem clicou. Outra pessoa recebe 409
  `tarefa_com_outra_pessoa`, a menos que peça para **assumir** (`take_over: true`), o que fica na auditoria.
- Toda ação trava o pedido e depois a tarefa (`SELECT ... FOR UPDATE`, mesma ordem do resto do sistema): duas
  leituras ao mesmo tempo não contam em dobro.
- Começar a separar leva o pedido para `em_separacao`; fechar os volumes leva para `embalado`.

### 4. Leitura
- `POST /fulfillment/tasks/{id}/scans` com o código lido: vale o **código de barras** (EAN), o **código interno**
  (ADR-0026) ou o **SKU** de uma variante da tarefa. A mesma rota serve para separação e conferência (a etapa vem do
  estado da tarefa).
- Código de item que não é da tarefa: 409 `item_errado`; quantidade acima do que falta: 409 `quantidade_excedida`.
  As leituras erradas **ficam gravadas** (quem, quando, código) para o indicador de acurácia.
- Quantidade por leitura: padrão 1 (bipar cada peça); a tela pode mandar mais (bipar 1 e digitar a quantidade).
- **Leitura obrigatória** por loja (padrão: sim). Desligada, a tela pode confirmar o item sem ler
  (`POST .../items/{item_id}/confirm`), e isso fica marcado como confirmação manual.

### 5. Falta na separação
- Quem separa registra a falta com motivo: `sem_saldo`, `avariado`, `nao_encontrado`.
- Terminar a separação exige que cada linha esteja separada ou com falta registrada (409 `separacao_incompleta`).
  Com alguma falta, a tarefa vai para `com_falta` e **o estoque não muda** até o gestor decidir.
- **Decisão do gestor** (`pedidos.cancelar`: dono e administrador):
  - `aguardar_reposicao`: zera as faltas e a tarefa volta para `a_separar`, mantendo o que já foi separado;
  - `cancelar_pedido`: cancela o pedido pelas regras do ADR-0022 (estorno da venda no estoque e devolução do
    pagamento online) e, **na mesma transação**, lança uma **saída de estoque** com a quantidade que faltou, motivo
    da falta e origem `divergencia`. Assim o saldo fica igual ao que existe de fato, sem ficar negativo (o estorno
    devolveu as peças antes).
- Substituir variante (com aceite do cliente) e retirar só o item que faltou (devolução parcial) ficam para depois:
  dependem de devolução parcial no pagamento.

### 6. Conferência e volumes
- A conferência lê de novo cada peça. Só fecha volumes com **100% conferido** (409 `conferencia_incompleta`).
- Divergência na conferência: "devolver à separação" (`return-to-picking`, com motivo) zera separado e conferido e a
  tarefa volta para `a_separar`.
- Fechar volumes informa de 1 a 20 volumes, cada um com peso e medidas opcionais (servem para a cotação de frete
  depois). Volumes ficam numerados 1/N, 2/N.

### 7. Relação com o avanço manual do pedido
- `POST /orders/{id}/status` para `em_separacao` ou `embalado` responde 409 `use_a_expedicao` quando o pedido tem
  tarefa aberta: o caminho é a tarefa.
- Retirada entregue direto (`confirmado → entregue`, balcão) cancela a tarefa aberta com o motivo "entregue sem
  expedição". Cancelar o pedido cancela a tarefa.
- `despachado` e `entregue` continuam pelo avanço manual até a parte B (romaneio).

### 8. Permissões
- `pedidos.expedir` (todos os papéis): fila, separar, ler, registrar falta, conferir, devolver à separação, fechar
  volumes.
- `pedidos.cancelar` (dono e administrador): decidir a falta.
- `empresa.editar`: ligar ou desligar a leitura obrigatória (`/fulfillment-settings`).

## Consequências
- Migração 0016 (só cria tabelas, todas com `tenant_id` e RLS): `fulfillment_settings`, `fulfillment_tasks`,
  `fulfillment_items`, `fulfillment_scans`, `fulfillment_shortages`, `fulfillment_packages`.
- O serviço de pedidos chama a expedição na confirmação, no cancelamento e na entrega direta, por um módulo leve
  (como `payments/ledger.py`), sem depender do resto da expedição.
- Indicadores (tempo pedido→despacho, acurácia) ficam para o dashboard; os dados já ficam gravados.
