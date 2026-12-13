# ADR-0027 — WhatsApp por link (wa.me) atrás do MessagingProvider (MSG-001)

Data: 13/12/2026 · Situação: aceita · Faixa A

## Contexto
O ADR-0011 decidiu dois modos de WhatsApp: link `wa.me` (padrão, gratuito) e API oficial do WhatsApp Business
(opcional, paga, com templates aprovados). A MSG-001 entrega o primeiro e deixa o segundo pronto para entrar sem
mudar as rotas.

## Decisão
1. **Interface `MessagingProvider`** no módulo `messaging`. O adaptador `link` não envia nada: devolve o número de
   destino, o texto e a URL `https://wa.me/<55+DDD+número>?text=<texto>`. A pessoa abre o link e toca em enviar.
2. **O texto é montado no servidor** com os dados do pedido (número, itens, total, situação), em nome da loja (nome
   da marca publicada; sem marca, o nome da empresa). O backend é a autoridade dos valores (regra 10): o painel e a
   loja não montam a mensagem.
3. **WhatsApp da loja** em `messaging_settings` (uma linha por empresa, com RLS), alterado por quem tem
   `empresa.editar`, com auditoria. Modo único por enquanto: `link`. `official_api_available` fica falso até a API
   oficial ser homologada em sandbox (regras e preços da Meta **[verificar]**).
4. **Rotas da MSG-001:** `GET/PATCH /messaging-settings` e `GET /orders/{id}/whatsapp` (lojista → cliente;
   409 `cliente_sem_telefone`). O texto e o telefone do cliente não vão para logs nem para a URL da nossa API.
5. **Fica para depois:** o botão "Combinar pelo WhatsApp" da loja (cliente → loja) entra com a página pública do
   pedido (loja virtual), usando o mesmo adaptador e o número da loja; mensagens automáticas pela API oficial via n8n.

## Alternativas rejeitadas
- **Texto montado no frontend:** duplicaria regras e permitiria valores divergentes do pedido.
- **Ligar a API oficial já:** exige conta Business verificada, templates aprovados e custo por conversa; sem
  sandbox não é declarada pronta (ADR-0009).
