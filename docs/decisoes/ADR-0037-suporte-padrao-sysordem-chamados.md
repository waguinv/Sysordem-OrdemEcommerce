# ADR-0037 — Suporte padrão SysOrdem: chamados para a Central e respostas de volta

- **Situação:** aceita
- **Data:** 14/12/2026
- **Tarefa:** SUP-001 (faixa A), parte A: chamados. A parte B (suporte remoto) vem em PR próprio.
- **Especificação:** `docs/especificacoes/21_SUPORTE_SYSORDEM_SPEC.md`

## Contexto

O responsável pediu (12/12/2026) que o Ordem+ E-commerce tenha o suporte padrão da SysOrdem, o mesmo do
SysOrdem ADM Clínicas, em todas as empresas e em todos os planos. A SysOrdem Central reúne numa fila única os
chamados de todos os produtos e devolve situação e resposta assinadas. O contrato já existe e está em uso
(`sysordem.support.ticket/v1` e `sysordem.support.event/v1`, `UNIVERSO-SYSORDEM.md` da Central); o produto só
precisa segui-lo.

## Decisão

1. **Contrato da Central, sem variação.** Produto `sysordem-ecommerce`. Envio `POST {SUPPORT_CENTRAL_URL}/v1/tickets`
   com `X-SysOrdem-Product`, `X-SysOrdem-Instance`, `X-SysOrdem-Timestamp`,
   `X-SysOrdem-Signature: sha256=hex(HMAC(segredo, "<ts>.<corpo>"))` e `Idempotency-Key` (o id do chamado).
   `201` ou `409` com `central_ref` contam como entregue.
2. **Caixa de saída na mesma transação** do chamado, entregue pelo worker (mesmo desenho do ADR-0036):
   espera 1, 2, 4… minutos até 60, até 12 tentativas. `408`, `429`, `5xx` e falha de rede reagendam; outro `4xx`
   marca falha na hora (segredo ou corpo errado: tentar de novo não adianta).
3. **Sem a Central configurada, não se abre chamado.** `POST /support/tickets` responde 409
   `central_indisponivel` e a tela oferece o WhatsApp do suporte, que está sempre disponível. Assim nenhum chamado
   fica parado numa fila que ninguém lê.
4. **Respostas de volta** em `POST /api/v1/support/central/events` (público, vale pela assinatura com o mesmo
   segredo e a janela de 300 s). Idempotente pelo `event_id`, e evento mais antigo que o último aplicado é
   ignorado (entrega fora de ordem é segura). Situações: `NEW` → `novo`, `IN_REVIEW` → `em_analise`,
   `RESOLVED` → `resolvido`. Nota interna da Central nunca chega aqui.
5. **Urgência:** o contrato não tem campo próprio. A Central marca urgente pelo texto; por isso, quando a pessoa
   marca "urgente", o relato vai com o prefixo `Urgente:`.
6. **Quem vê o quê.** Qualquer membro abre chamado e vê os que abriu. Quem tem `empresa.editar` (dono e
   administrador) vê todos os chamados da empresa. Resposta ou mudança de situação nova acende o sino de quem abriu
   até ele abrir o chamado.
7. **O que sai da plataforma (LGPD):** nome e código público (`slug`) da empresa, nome, e-mail e papel de quem
   abriu, código e rota modelo da tela, versão do app e o relato. Nunca dados de clientes finais, pedidos, valores,
   documentos ou senhas. O relato é texto livre: a tela avisa para não escrever dados de clientes.
8. **Limite:** 10 chamados por pessoa por hora (429 `muitos_chamados`), contra clique repetido e abuso.
9. **WhatsApp do suporte:** número configurado pela plataforma (`SUPPORT_WHATSAPP`). A API devolve o link
   `wa.me` já com nome e código da empresa e nome de quem pede; o número nunca é digitado no navegador.

## Configuração (servidor)

| Variável | Uso |
|---|---|
| `API_SUPPORT_CENTRAL_URL` | Endereço da API da Central (termina em `/api`) |
| `API_SUPPORT_CENTRAL_SECRET` | Segredo HMAC do produto na Central (32+ caracteres; menor que isso, desligado) |
| `API_SUPPORT_INSTANCE_ID` | Ex.: `ecommerce-prod` |
| `API_SUPPORT_WHATSAPP` | Número do WhatsApp do suporte, só dígitos com DDI |

Na Central: cadastrar o produto `sysordem-ecommerce` em **Universo SysOrdem → Configurar**, com o endereço de
eventos `https://lojavirtual.sysordemsistemas.com.br/api/v1/support/central/events` e a verificação
`https://lojavirtual.sysordemsistemas.com.br/health`. O segredo vai de servidor para servidor, nunca por chat ou Git.

## Consequências

- O suporte funciona igual em todos os produtos SysOrdem; a Central não precisa mudar.
- Sem a Central configurada o botão continua útil (WhatsApp).
- Os códigos de tela vêm do catálogo da faixa B (SUP-002); a API aceita o formato e não confere a lista.
- **Não verificado até homologar com a Central real:** entrega de ponta a ponta e eventos de volta. Os testes
  cobrem assinatura, janela, idempotência, reenvio e isolamento com um servidor falso.
