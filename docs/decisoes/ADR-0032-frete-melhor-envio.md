# ADR-0032: Frete, parte 1: conexão com o Melhor Envio e cotação

- **Status:** proposto (SHP-001, parte A)
- **Data:** 13/12/2026
- **Relacionados:** `19_EXPEDICAO_SPEC.md` §4 (adaptador `ShippingProvider`), ADR-0023 (conexão OAuth do pagamento),
  ADR-0030 e ADR-0031 (volumes e romaneio)

## Contexto

A SHP-001 pede o adaptador de transporte e o Melhor Envio em sandbox. O Melhor Envio é o primeiro provedor porque
atende quem não tem contrato com os Correios. A API (documentação oficial, conferida em 13/12/2026):

- OAuth2 com código de autorização: `{base}/oauth/authorize` e `POST {base}/oauth/token`; o token vale 30 dias e se
  renova com o `refresh_token`. Permissões (scopes) pedidas na autorização; só as necessárias.
- Sandbox em `https://sandbox.melhorenvio.com.br`, produção em `https://melhorenvio.com.br`. Toda chamada leva
  `User-Agent` com o nome da aplicação e um e-mail de contato.
- Cotação: `POST /api/v2/me/shipment/calculate` com CEP de origem, CEP de destino e volumes (cm e kg). Devolve um
  serviço por linha (preço, prazo mínimo e máximo, transportadora) ou o motivo de não atender.
- Etiqueta: carrinho → compra (usa o **saldo da carteira** da loja) → geração → impressão; cancelamento e rastreio.

Comprar etiqueta gasta dinheiro da loja num sistema de terceiro. A regra do projeto é integração **somente leitura até a
homologação**. Por isso a SHP-001 foi dividida:

- **Parte A (este ADR):** conectar a conta do Melhor Envio e cotar frete. Só consulta.
- **Parte B (depois do teste no sandbox):** comprar, imprimir, cancelar e rastrear etiquetas, e o aviso de despacho.

## Decisões

### 1. Adaptador
- Interface `ShippingProvider` em `shipping/provider.py` (como `PaymentProvider`): `authorization_url`,
  `exchange_code`, `refresh`, `quote`. A parte B acrescenta etiqueta e rastreio.
- O serviço só conversa com a interface; os testes usam um adaptador falso com os mesmos formatos.
- Erros do provedor nunca carregam o corpo da resposta nem tokens.

### 2. Conexão da loja (1 clique, OAuth)
- Mesmo desenho da conta de pagamento (ADR-0023): `POST /shipping/account/connect` devolve o endereço de autorização;
  o retorno `GET /shipping/{provider}/callback` vale só com o `state` de uso único (10 minutos, ligado à empresa, ao
  provedor e ao usuário da sessão), troca o código pelos tokens, cifra e grava.
- Tokens cifrados com a chave da plataforma (`API_PAYMENTS_KEY`, AES-256-GCM, o mesmo `TokenCipher`), com campo
  próprio (`frete:access`, `frete:refresh`): token de pagamento não abre como token de frete e vice-versa.
- Renova sozinho quando faltam menos de 7 dias para vencer; autorização recusada marca a conta como `expirada`.
- Permissões pedidas na parte A: `shipping-calculate` e `users-read` (nome da conta para conferência). A parte B pede
  as de etiqueta e a loja autoriza de novo, sabendo que a compra usa o saldo da carteira.
- Conectar e desconectar: `pagamentos.configurar` (só o dono), porque a conta passa a gastar saldo na parte B. Ver a
  situação: `empresa.ver`.
- Sandbox ou produção é da plataforma (`API_ME_API_URL`), não da loja: a conta mostra `live_mode`.

### 3. Origem do frete
- CEP de origem por loja em `/shipping-settings` (`empresa.editar`). Sem CEP de origem, cotar responde 409
  `origem_nao_configurada`, com o caminho para a configuração.

### 4. Cotação
- `POST /shipping/quotes` (CEP de destino, volumes com peso e medidas, valor declarado opcional): cotação livre, para
  o balcão ou o WhatsApp. `pedidos.expedir`.
- `GET /orders/{id}/shipping-quotes`: cota com o CEP de entrega do pedido e os **volumes fechados** na expedição
  (parte A da FUL-001). Exige pedido de entrega (`pedido_de_retirada`), CEP de entrega e volumes com peso e as três
  medidas (`volumes_sem_medidas`, com a lista). O valor declarado é o subtotal do pedido.
- Resposta: uma linha por serviço, com `available`; serviço que não atende vem com o motivo do provedor (texto curto),
  para a tela mostrar riscado em vez de sumir.
- A cotação não grava nada: o frete do pedido continua sendo o `shipping_amount` combinado. Gravar o serviço escolhido
  entra na parte B (é dele que sai a etiqueta).
- Limites: até 20 volumes; peso de 1 g a 30 kg e medidas de 1 a 200 cm por volume (validação nossa, antes de chamar o
  provedor; cada transportadora tem os próprios limites e responde "não atende").

### 5. Fora desta parte
- Peso e medidas no cadastro do produto (cotação na loja virtual antes do pedido existir): fica para a tarefa da
  loja virtual.
- Correios com contrato: segundo adaptador, depois.

## Consequências
- Migração 0018: tabelas `shipping_accounts` e `shipping_settings`, com `tenant_id` e RLS. Só cria.
- Configuração nova da plataforma: `API_ME_CLIENT_ID`, `API_ME_CLIENT_SECRET`, `API_ME_REDIRECT_URI`,
  `API_ME_API_URL` (padrão: sandbox), `API_ME_USER_AGENT` e `API_SHIPPING_RETURN_URL`. Sem elas, o frete fica
  indisponível (`frete_indisponivel`), sem quebrar o resto.
- **[verificar no sandbox]** formato exato do serviço que não atende o trecho, e se `GET /api/v2/me` traz o nome com a
  permissão `users-read`. Nada de frete é declarado pronto antes disso (ADR-0009).
