# ADR-0036 — Automações: eventos assinados para o n8n que já existe

- **Status:** proposto (AUT-001)
- **Data:** 14/12/2026
- **Relacionados:** ADR-0007 (n8n em modo fila), ADR-0022 (pedidos), ADR-0019 (estoque), ADR-0024 (worker), ADR-0035 (PDV), ADR-0028 (e-mail)

## Contexto

O plano pede três automações no MVP: avisar novo pedido, pagamento confirmado e estoque baixo, mais um resumo do dia ("pronto quando: resumo do dia chega"). O ADR-0007 previa um n8n próprio em modo fila. No servidor compartilhado o disco está 95% cheio e já roda um n8n do dono. **Decisão do responsável (14/12/2026): usar o n8n que já existe**, sem subir outro. As regras do ADR-0007 continuam: o n8n só reage a eventos assinados e nunca decide dinheiro, estoque ou fiscal.

## Decisões

### 1. Eventos da v1

| Evento | Quando | Conteúdo (sem dado pessoal de cliente) |
|---|---|---|
| `pedido.novo` | pedido fechado (`aguardando_pagamento`) ou venda do PDV | número, canal, total, quantidade de itens |
| `pagamento.confirmado` | pedido confirmado (à mão, Pix ou cartão, PDV) | número, canal, total, forma de pagamento |
| `estoque.baixo` | o disponível de uma variante **cruza** o limite da empresa (de acima para igual ou abaixo); o worker confere a cada rodada e só avisa de novo depois que ela subir e cair outra vez | SKU, produto, grade, disponível, limite |
| `resumo.diario` | uma vez por dia, na hora escolhida pela empresa (horário de Brasília) | data, pedidos novos, vendas confirmadas (quantidade e total), vendas do PDV, cancelados, variantes em estoque baixo |
| `teste` | botão "enviar teste" da configuração | só a empresa |

Todo evento leva `id` (UUID, para o n8n descartar repetidos), `type`, `occurred_at`, a empresa (`id`, `name`) e o `notify_email` configurado. Nome, CPF, telefone e endereço de cliente **não** saem (LGPD: o aviso diz "pedido 15, R$ 120,00", e o detalhe fica no painel).

### 2. Caixa de saída na mesma transação (outbox)

Os avisos de pedido e pagamento são gravados na tabela `automation_events` **na mesma transação** da mudança que os gerou: se a venda for desfeita, o aviso some junto, e se a venda ficar, o aviso fica. Estoque baixo e resumo do dia são gravados pelo worker. Grava só se a empresa ligou as automações e marcou aquele evento.

### 3. Entrega assinada pelo worker

- O worker (ADR-0024) entrega os pendentes por `POST` no endereço da plataforma (`API_AUTOMATION_WEBHOOK_URL`), com corpo JSON e os cabeçalhos:
  - `X-Ordem-Evento`: o tipo;
  - `X-Ordem-Id`: o id do evento;
  - `X-Ordem-Timestamp`: segundos desde 1970;
  - `X-Ordem-Assinatura`: `sha256=` + HMAC-SHA256 com o segredo `API_AUTOMATION_SECRET` sobre `"{timestamp}.{corpo}"`.
- O n8n confere a assinatura e recusa timestamp com mais de 5 minutos de diferença (contra reenvio).
- Resposta 2xx: entregue. Outra resposta ou falha de rede: nova tentativa com espera crescente (1, 2, 4… minutos, até 1 hora entre tentativas). Depois de **24 horas**, o evento fica `falhou` e não é mais tentado. A entrega é "pelo menos uma vez".
- Sem endereço ou segredo na plataforma, nada é enviado: o worker não procura estoque baixo nem monta o resumo, e os pendentes viram `falhou` ("n8n não configurado na plataforma"). O resto do sistema não muda.
- Uma entrega de no máximo 10 segundos por evento, e no máximo 100 eventos por rodada, para não segurar o worker.

### 4. Configuração por empresa

`GET/PUT /automation-settings` (`empresa.ver` / `empresa.editar`):
- ligado ou desligado (padrão: **desligado**);
- quais eventos;
- e-mail que recebe os avisos (obrigatório para ligar);
- limite de estoque baixo (0 a 999; padrão 2);
- hora do resumo diário (0 a 23; padrão 20h).

`POST /automation-settings/test` grava um evento `teste` (409 se a plataforma não tem o n8n configurado). `GET /automation-events` mostra as últimas entregas (situação, tentativas, último erro), para a loja ver se os avisos estão saindo.

### 5. Os fluxos do n8n

Os fluxos ficam versionados em `infra/n8n/` (JSON para importar): um webhook recebe tudo, confere a assinatura e o horário, descarta id repetido e envia o e-mail do aviso (SMTP do n8n). O n8n é do dono e fica fora da atualização automática: importar e ligar os fluxos é um passo manual do dono.

## Consequências

- Aviso nunca se perde por queda do n8n: fica na caixa de saída e é reenviado.
- Aviso pode chegar repetido (rede caiu depois do 2xx): o fluxo descarta pelo id.
- Uma linha por evento: o worker apaga do banco os entregues há mais de 30 dias. Isso é limpeza de fila, não de registro financeiro.

## Dúvidas registradas

- **[verificar]** a licença do n8n para uso em SaaS comercial continua pendente (ADR-0007). O uso aqui é interno: o editor não é exposto a clientes.
- Integração **NÃO verificada** com o n8n real até o dono importar o fluxo e enviar o evento de teste.
