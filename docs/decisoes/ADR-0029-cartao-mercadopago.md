# ADR-0029: Cartão de crédito pelo Mercado Pago (token do formulário seguro, parcelas)

- **Status:** proposto (PAY-002)
- **Data:** 13/12/2026
- **Relacionados:** ADR-0023 (pagamentos, Pix), ADR-0009 (adaptadores), ADR-0022 (pedidos), `11_SECURITY_LGPD.md`

## Contexto

O PAY-001 entregou o Pix. O PAY-002 acrescenta o cartão de crédito com parcelas no mesmo provedor, nas mesmas rotas e
tabelas, sem que o número do cartão passe pelo servidor da SysOrdem.

Documentação consultada (Mercado Pago Developers, API de Orders, 13/12/2026):
- `POST /v1/orders` com `payment_method {id: <bandeira>, type: "credit_card", token, installments}`;
- order aprovada: `status = processed`, `status_detail = accredited`; recusada: HTTP **402** com a order no corpo
  (`status = failed`, motivo em `status_detail`: `insufficient_amount`, `bad_filled_card_data`, `invalid_card_token`,
  `high_risk`, `rejected_by_issuer`, `required_call_for_authorize`, `card_disabled`, `max_attempts_exceeded`,
  `amount_limit_exceeded`, `invalid_installments`, `processing_error`); em análise: `processing`; desafio 3DS:
  `action_required` / `pending_challenge`;
- 3DS desligado por padrão (`transaction_security.validation = never`);
- as parcelas e a bandeira vêm do SDK JS do Mercado Pago no navegador (`getInstallments`, `getPaymentMethods`), com a
  **chave pública do vendedor**;
- em integração com OAuth (marketplace), a chave pública e o token de acesso são os do vendedor.

## Decisões

### 1. O cartão nunca passa pelo nosso servidor
- O navegador usa o formulário seguro do Mercado Pago (Card Payment Brick ou Core Methods do SDK JS) com a chave pública
  da conta conectada. O SDK devolve um **token de uso único**; a API recebe só o token, a bandeira
  (`payment_method_id`) e o número de parcelas.
- Número, validade e código de segurança nunca chegam à API, nunca vão para banco, log ou auditoria. O token também
  não é gravado.
- A chave pública vem na resposta do OAuth (`public_key`) e fica gravada na conta, sem cifra (é pública).
  **[verificar no sandbox]** se o campo vem na troca do código e na renovação. Conta sem chave pública: cartão
  responde 409 `cartao_indisponivel` e o Pix continua funcionando.
- Nova rota `GET /payments/checkout-config` (`pedidos.confirmar`): provedor, formas de pagamento disponíveis e chave
  pública, para a tela montar o formulário. A loja virtual pública ganha a versão dela junto com o checkout (WEB-002).

### 2. Cobrança com cartão
- Mesma rota `POST /orders/{id}/payments`, com `method: "cartao_credito"` e o bloco `card`
  (`token`, `payment_method_id`, `installments` de 1 a 12). Valor = total do pedido (o backend decide o valor).
- **Juros do parcelamento:** quem paga é o comprador, nas condições que o Mercado Pago mostra no formulário;
  o pedido continua com o mesmo total. Parcelamento sem juros pago pela loja depende da configuração da conta no
  Mercado Pago e fica fora do PAY-002.
- A resposta do provedor à criação vem de uma chamada nossa, autenticada com o token da loja: pode ser usada como
  verdade (diferente do corpo do webhook).
  - **aprovado** e valor igual ao total: cobrança `aprovado` e pedido **confirmado na hora**, forma `cartao_credito`,
    na mesma transação. Valor diferente: `falhou` (conferência humana), como no Pix.
  - **recusado:** a cobrança fica gravada como `falhou`, com um **motivo resumido** (`failure_reason`) para a tela
    explicar sem expor o detalhe do provedor: `saldo_insuficiente`, `dados_incorretos`, `autorizar_com_banco`,
    `cartao_bloqueado`, `recusado_por_seguranca`, `pagamento_duplicado`, `muitas_tentativas`, `recusado`.
    O motivo vem do `status_detail` da API de Orders (tabela acima; os nomes antigos `cc_rejected_*` da API de
    Payments também são aceitos). **[verificar no sandbox]** onde o motivo aparece na resposta (na order ou no
    pagamento). Motivo desconhecido vira `recusado`.
  - **em análise** (`processing`) ou qualquer situação não reconhecida: fica `pendente`; o webhook resolve, como no Pix.
- **Idempotência:** a chave enviada ao Mercado Pago é derivada do token do cartão. Dois envios com o mesmo token
  devolvem a mesma cobrança (200), sem cobrar duas vezes.
- **Limite de tentativas:** 5 recusas de cartão no mesmo pedido → 409 `muitas_tentativas` (barra teste de cartões
  roubados). A tentativa seguinte exige outro pedido.
- **3DS:** não ativado no PAY-002 (padrão do provedor). Fica registrado para quando a loja pública tiver checkout
  (o desafio precisa de tela no navegador do comprador).
- CPF do pagador: opcional (`payer_cpf`), enviado ao Mercado Pago quando informado, **não gravado**.

### 3. Pix pendente e cartão no mesmo pedido
- O comprador pode desistir do Pix e pagar com cartão: o Pix pendente vira `cancelado` (motivo "Pagamento por outra
  forma") na mesma transação da cobrança com cartão.
- Cartão `pendente` (em análise) bloqueia nova cobrança: 409 `pagamento_em_analise`.
- Se o Pix cancelado for pago depois mesmo assim, ou se dois pagamentos forem aprovados para o mesmo pedido, o
  segundo é **devolvido sozinho** (motivo "Pedido já pago por outra cobrança"). Pedido confirmado à mão (dinheiro,
  maquininha) continua como no ADR-0023: o pagamento online fica `aprovado` para conferência.

### 4. Devolução e cancelamento
Iguais ao Pix (ADR-0023 §6): cancelar pedido pago pede a devolução total; a rota `/refund` repete. O estorno no cartão
aparece na fatura do comprador conforme o prazo do emissor.

## Consequências
- Migração 0015 (só acrescenta): `payment_accounts.public_key`; em `payments`: `installments`, `card_brand`,
  `failure_reason`; forma `cartao_credito` liberada nas regras do banco.
- O adaptador ganha `create_card`; provedores futuros declaram `cartao_credito` em `methods` quando suportarem.
- **Nada disso está testado no sandbox ainda** (ADR-0009): os testes usam o adaptador falso com os formatos da
  documentação. O cartão só é declarado pronto depois do teste com cartões de teste do Mercado Pago.

## Dúvidas registradas
- Taxas do cartão e prazo de recebimento: **[verificar]** na tabela oficial antes de anunciar ao lojista.
- Débito online e carteiras (Google Pay, Apple Pay): fora do PAY-002.
