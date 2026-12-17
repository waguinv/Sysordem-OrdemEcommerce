# ADR-0045 — Finalização do pedido na loja: dados do cliente, entrega, Pix ou combinar

- **Situação:** aceita
- **Data:** 17/12/2026
- **Tarefa:** WEB-002 (API na faixa A, telas na faixa B)
- **Base:** ADR-0044 (loja pública), ADR-0020 (pedidos e preço travado), ADR-0023 (Mercado Pago e Pix),
  ADR-0024 (vencimento de pedidos e reservas), ADR-0032 (frete), spec 08 (e-commerce).
- **Escolhas do dono (17/12/2026):** Pix online quando a loja ligou o Mercado Pago, senão "combinar com a loja";
  o cliente informa nome, WhatsApp e endereço (e-mail e CPF opcionais); rascunho de política de privacidade
  para revisão profissional.

## Contexto

A loja mostra o catálogo e confere a sacola (ADR-0044), mas não fecha pedido. O painel já cria pedidos com preço
travado, reserva de estoque e vencimento, calcula entrega e gera Pix pelo Mercado Pago. Falta ligar isso a uma
pessoa sem login, sem abrir brecha para preço, estoque ou dados de outras pessoas.

## Decisão

1. **Rotas novas, sem login**, todas sob `/api/v1/storefront/{slug}` e com a empresa achada pelo `slug` no servidor:
   - `POST /delivery-options`: opções de entrega para o CEP. O subtotal vem da sacola conferida no servidor,
     nunca de um número do navegador.
   - `POST /orders` (com `Idempotency-Key`): cria o pedido do canal `loja` já fechado (`aguardando_pagamento`).
   - `GET /orders/{token}`: a página do pedido.
   - `POST /orders/{token}/pix`: gera o Pix do pedido, ou devolve o que já está pendente.
2. **Preço e frete são do servidor.** O pedido refaz a conta como no painel (preço, atacado, frete pela opção
   escolhida). O navegador manda o `expected_total` que mostrou; se o total do servidor for outro, responde
   409 `total_mudou` com o total novo e nada é criado. Ninguém paga um valor que não viu.
3. **Estoque:** o pedido reserva como o do painel. Falta de estoque responde 409 `estoque_insuficiente` e nada fica
   reservado.
4. **Cliente sem cadastro.** O pedido guarda só a cópia do que a pessoa digitou (nome, WhatsApp, e-mail e CPF
   opcionais, endereço). Ele **não** se liga a um cliente do cadastro pelo telefone ou pelo e-mail. Senão,
   bastaria digitar o telefone de um cliente de atacado para ganhar o preço dele, ou ligar pedidos ao cadastro
   de outra pessoa. A loja pode cadastrar o cliente depois, pelo painel.
5. **Pagamento:**
   - **Pix online** só aparece quando a loja tem a conta do Mercado Pago conectada. Ele pede e-mail, que o
     Mercado Pago exige. O pedido vence no prazo do canal online (30 min por padrão, configurável) e, pago,
     confirma sozinho pelo aviso do provedor, como no painel.
   - **Combinar com a loja:** sem Pix online, ou se a pessoa preferir, o pedido fica `aguardando_pagamento` com o
     prazo dos pedidos manuais (24 h por padrão). A página do pedido mostra o WhatsApp da loja com uma mensagem
     pronta, que traz o número do pedido.
   - Cartão na loja fica para depois do Pix: exige o formulário seguro do provedor no navegador (PAY-002).
6. **Página do pedido por código secreto.** A criação devolve um `token` aleatório (32 bytes). O banco guarda só o
   *hash* dele. Quem tem o link vê o pedido; sem o link, nada se descobre (número e id do pedido não servem).
   A página mostra só o que a própria pessoa digitou e o estado do pedido.
7. **Abuso:** CSRF em todas as rotas que gravam. Limite por IP no cálculo de entrega e na criação de pedido (cada
   pedido reserva estoque). Redis fora do ar → 503, como no login.
8. **Ator do sistema:** o pedido é criado sem usuário (`created_by` vazio), com o canal `loja` na trilha de
   auditoria. O limite de desconto da equipe não se aplica (não há desconto na loja). A regra "abaixo do custo"
   também não se aplica: o preço é o que a loja publicou.
9. **Privacidade (LGPD):** a loja é a controladora dos dados dos clientes dela, e o Ordem+ é o operador. A
   finalização mostra o aviso e o link da política de privacidade da loja. O texto é um **rascunho**, marcado
   assim na tela até a revisão por um profissional.

## Consequências

- Uma migração **aditiva**: coluna `orders.public_token_hash` com índice único. Não apaga nem transforma dados.
- O pedido da loja entra no painel, no aviso ao n8n (`pedido.novo`) e no vencimento automático, como os demais.
- PWA (manifest com o nome, as cores e o ícone de cada loja) e a página do pedido entram nas telas (faixa B).

## Fora desta decisão

- Cartão na loja, cupom de desconto, conta do cliente com login e histórico de pedidos.
- Notas fiscais (depois do MVP).
