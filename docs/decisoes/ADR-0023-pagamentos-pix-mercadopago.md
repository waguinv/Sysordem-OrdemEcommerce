# ADR-0023 — Pagamentos: cada loja escolhe o provedor; Pix pelo Mercado Pago primeiro

- **Status:** proposto (PAY-001)
- **Data:** 12/12/2026
- **Relacionados:** ADR-0009 (pagamentos por adaptador), ADR-0022 (pedidos), ADR-0019 (estoque), `08_ECOMMERCE_SPEC.md`, `11_SECURITY_LGPD.md`, `18_ACCEPTANCE_CRITERIA.md`

## Contexto

O pedido fechado espera pagamento (`aguardando_pagamento`, ADR-0022). Hoje só a confirmação manual existe. O PAY-001 liga o primeiro provedor (Mercado Pago, ADR-0009) para que o Pix confirme o pedido sozinho, com webhook validado e idempotente (`18_ACCEPTANCE_CRITERIA.md`).

Decisões do responsável (12/12/2026):

- **a loja conecta o Mercado Pago em 1 clique** (OAuth), em vez de colar chaves. Isso altera o ADR-0009, que previa o lojista colar as credenciais;
- **só Pix no PAY-001**; cartão (formulário seguro do Mercado Pago na tela) vira o PAY-002;
- **cada loja escolhe qual serviço de pagamento usa** (12/12/2026). A estrutura fica pronta para os próximos provedores entrarem só como adaptadores, sem mudar rotas nem tabelas.

Documentação consultada (Mercado Pago Developers, API de Orders, 12/12/2026): `POST /v1/orders` com `payment_method {id: "pix", type: "bank_transfer"}` e `expiration_time` (duração ISO 8601); resposta com `qr_code`, `qr_code_base64` e `ticket_url`; `POST /v1/orders/{id}/cancel` e `/refund`; cabeçalho `X-Idempotency-Key`; webhook do tópico `order` assinado em `x-signature` (`ts` e `v1`, HMAC-SHA256 do manifesto `id:<data.id>;request-id:<x-request-id>;ts:<ts>;`); OAuth com PKCE (S256), token de acesso de 180 dias e `refresh_token` renovado a cada troca.

## Decisões

### 0. A loja escolhe o provedor

- A plataforma tem um **registro de provedores** (`payments/registry.py`): cada adaptador declara nome, rótulo, formas de pagamento e modo de conexão. Só aparecem para a loja os que a plataforma configurou (`GET /payments/providers`).
- A conta de recebimento é **uma por empresa** e guarda o provedor escolhido; cobranças, retorno da autorização (`/payments/{provider}/callback`) e webhook (`/webhooks/{provider}`) carregam o nome do provedor.
- Trocar de provedor = conectar outro: a conta anterior é substituída e o Pix pendente dela deixa de valer.
- Novo provedor (Asaas, Pagar.me, Efí, Stripe…): escrever o adaptador, registrá-lo e incluir o nome nas regras do banco (migração). Provedor que só funciona com chave colada pelo lojista (sem OAuth) ganha o modo de conexão `chave` quando for integrado.

### 1. Conta conectada por OAuth (substitui "colar chaves" do ADR-0009)

- Para o Mercado Pago, a SysOrdem tem **uma aplicação**. A configuração da plataforma (variáveis de ambiente, nunca no Git) traz `client_id`, `client_secret`, a assinatura secreta do webhook e o endereço de retorno.
- O **dono** escolhe o provedor e clica em "Conectar": a API gera `state` aleatório e `code_verifier` (PKCE S256), guarda no Redis por **10 minutos, uso único**, ligado à empresa e ao usuário, e devolve o endereço de autorização.
- No retorno, a API confere o `state`, exige que a sessão seja do mesmo usuário (o cookie de sessão é `SameSite=Lax`, então vai junto na volta do Mercado Pago), troca o `code` pelos tokens e leva o navegador de volta ao painel com `?mp=conectado` ou `?mp=erro&motivo=<código>`. Nenhum detalhe do provedor vai para a tela ou para o log.
- Só o dono conecta ou desconecta (`pagamentos.configurar`): é quem decide para onde vai o dinheiro. Dono e administrador veem a situação (`pagamentos.ver`). A equipe gera cobrança de pedido (`pedidos.confirmar`), sem ver a conta.
- Uma conta por empresa. Conectar de novo troca a conta. Desconectar apaga os tokens; o Pix pendente vira `cancelado` (sem token não há como conferir).
- Sem a aplicação configurada na plataforma, as rotas respondem 409 `pagamentos_indisponiveis` e o resto do sistema funciona normalmente.

### 2. Tokens cifrados

- `access_token` e `refresh_token` ficam **cifrados no banco** (AES-256-GCM, chave da plataforma em variável de ambiente, com identificador de chave para permitir troca futura). Nunca saem pela API, nunca vão para log ou auditoria.
- Renovação: ao usar a conta, se o token vence em menos de 30 dias, renova antes. Se o Mercado Pago recusar a renovação (autorização revogada), a conta fica **`expirada`** e o painel pede para conectar de novo.
- `live_mode` vem do Mercado Pago e aparece na tela: credenciais de teste nunca recebem dinheiro de verdade.

### 3. Cobrança Pix do pedido

- Só para pedido em `aguardando_pagamento`. Valor = total do pedido; vencimento = o do pedido (`expires_at`; loja 30 min, manual 24 h, ADR-0022).
- **Uma cobrança pendente por pedido:** pedir de novo devolve a mesma (200), sem cobrar duas vezes. A chave de idempotência enviada ao Mercado Pago é derivada da cobrança, então uma repetição por falha de rede não cria duas cobranças lá.
- A chamada ao provedor acontece **com o pedido travado** (tempo-limite de 10 s): dois cliques esperam um pelo outro e recebem o mesmo Pix. Se ela falhar, nada é gravado (502 `provedor_fora_do_ar`).
- O e-mail do pagador (exigido pelo Mercado Pago) vem do pedido ou do cliente e **não é gravado** na cobrança. O CPF não é enviado no PAY-001. **[verificar no sandbox]** se o Pix pela API de Orders aceita pagador sem CPF.
- **[verificar]** os limites de `expiration_time` do Pix (mínimo e máximo) na documentação oficial; se 30 minutos estiver abaixo do mínimo, a cobrança usa o mínimo do provedor e o pedido continua vencendo no prazo dele.

### 4. Webhook: a verdade vem da consulta, não do aviso

- Rota pública `/webhooks/{provider}` (Mercado Pago: `/webhooks/mercadopago`). Valida a assinatura em tempo constante e recusa `ts` fora de **5 minutos** (401).
- Cada aviso é registrado uma vez (`x-request-id` único): repetição responde 200 sem refazer nada.
- O corpo **nunca** é usado como verdade. A API acha a empresa pela cobrança (`data.id` = id da order no Mercado Pago), consulta a order com o token daquela empresa e só então decide. Aviso de cobrança desconhecida responde 200 e é ignorado.
- Como a rota não tem empresa no contexto, a busca "order do provedor → empresa" usa uma segunda política de RLS, só de leitura, que mostra **apenas a cobrança cujo id do provedor o aviso informou**; todo o resto roda dentro do contexto da empresa, com o RLS normal.
- Falha ao consultar o Mercado Pago → 502, e ele reenvia depois.

### 5. Efeito no pedido

| Situação no Mercado Pago | Pedido | Cobrança |
|---|---|---|
| pago (`processed`/`accredited`) e pedido aguardando | **confirmado**, forma `pix`, ator "Mercado Pago" no histórico | `aprovado` |
| pago, mas o pedido já foi cancelado ou venceu | continua cancelado | devolução pedida sozinha → `estorno_solicitado` |
| cancelado ou vencido lá | nada | `cancelado` / `expirado` |
| devolvido (`refunded`) | nada | `estornado` |

- A confirmação reaproveita a regra do ADR-0022 (reserva vira venda, evento no histórico). Ela é idempotente: confirmar de novo não muda nada.
- Valor pago diferente do total não confirma: a cobrança fica `falhou` e o pedido continua aguardando, para conferência humana.
- O pedido que **vence** com Pix pendente: a cobrança vira `expirado` e a API pede o cancelamento da order no Mercado Pago (melhor esforço). Se o pagamento ainda assim chegar, cai na linha 2 da tabela: devolve sozinho.

### 6. Cancelar pedido pago devolve o dinheiro

- Cancelar um pedido com Pix `aprovado` (regra do ADR-0022: dono e administrador, com motivo) marca a cobrança como `estorno_solicitado` na mesma transação. **Depois** do commit, pede a devolução total ao Mercado Pago.
- Se o Mercado Pago falhar, a cobrança continua `estorno_solicitado` e a rota `/refund` repete o pedido de devolução. O aviso `refunded` do webhook fecha em `estornado`.
- Nada se apaga: cada mudança da cobrança vira evento e auditoria (regra 9).
- Prazo de devolução do provedor: 90 dias após o pagamento (documentação do Mercado Pago). Depois disso a devolução é manual e fora do sistema.

### 7. Adaptador

Interface `PaymentProvider` (ADR-0009), com o que o PAY-001 usa: `authorization_url`, `exchange_code`, `refresh`, `create_pix`, `get_charge`, `refund`, `verify_webhook`. O Mercado Pago é o único adaptador real; os testes usam um adaptador falso fiel aos formatos documentados. **Nenhum provedor é declarado pronto sem passar no sandbox** (ADR-0009): o PAY-001 entrega o código e os testes de contrato; o teste no sandbox depende de a SysOrdem criar a aplicação de teste no Mercado Pago.

## Consequências

- O lojista não toca em chave nenhuma; a SysOrdem passa a ser responsável pela aplicação no Mercado Pago (cadastro, assinatura secreta, endereço do webhook).
- Novas variáveis de ambiente: `API_MP_CLIENT_ID`, `API_MP_CLIENT_SECRET`, `API_MP_WEBHOOK_SECRET`, `API_MP_REDIRECT_URI`, `API_PAYMENTS_RETURN_URL`, `API_PAYMENTS_KEY`. Cada provedor novo traz as suas.
- Duas dependências no backend: cliente HTTP (já usado nos testes) e `cryptography` (cifra dos tokens).
- O worker (ADR-0024) cancela os pedidos vencidos e, com eles, o Pix pendente (no sistema). A cobrança não é cancelada no provedor: se o cliente pagar depois, o dinheiro é devolvido sozinho.
- Limite de requisições no webhook fica para a tarefa de rate-limit dos endpoints públicos.

## Dúvidas registradas (não bloqueiam o PAY-001)

- Taxas e prazo de recebimento do Pix no Mercado Pago: **[verificar]** na tabela oficial antes de anunciar ao lojista.
- Split de pagamento (comissão da SysOrdem): fora do PAY-001.
