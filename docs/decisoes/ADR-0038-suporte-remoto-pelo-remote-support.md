# ADR-0038 — Suporte remoto pelo SysOrdem Remote Support

- **Situação:** aceita
- **Data:** 15/12/2026
- **Tarefa:** SUP-001 (faixa A), parte B. A parte A (chamados) é a ADR-0037.
- **Especificação:** `docs/especificacoes/21_SUPORTE_SYSORDEM_SPEC.md`

## Contexto

O "Preciso de ajuda" do padrão SysOrdem tem um cartão **Iniciar suporte remoto**: o técnico da SysOrdem vê a tela do
cliente pelo RustDesk, gerenciado pelo painel **SysOrdem Remote Support** (`https://remoto.sysordemsistemas.com.br`).
O painel já tem o contrato pronto para os produtos (`docs/integracao/suporte-remoto-pelos-produtos.md`, contrato v1,
ADR-006 de lá), usado pelo ADM Clínicas.

## Decisão

1. **Contrato v1 do painel, sem variação.** Produto `sysordem-ecommerce`. Chamadas só do servidor, assinadas como
   os chamados da Central (`X-SysOrdem-Signature: sha256=hex(HMAC(segredo, "<ts>.<corpo exato>"))`), com o segredo
   **próprio** desta integração:
   - `POST /api/v1/integracao/produtos/suporte-remoto` pede o link da página de suporte;
   - `POST /api/v1/integracao/produtos/suporte-remoto/situacao` diz se o técnico pediu acesso.
2. **Rotas daqui:** `POST /support/remote` (devolve o link) e `GET /support/remote/status` (situação, para o aviso
   "o técnico pediu acesso"). Qualquer membro da empresa pode pedir, como no ADM Clínicas.
3. **O link não é guardado nem registrado em log** (o acesso vai depois do `#`). Guardamos só o pedido
   (`remote_support_requests`: empresa, quem pediu, número do chamado no painel, validade do link e datas).
   Pedido aberto há menos de 8 h é reaproveitado: o painel gera outro link para o mesmo chamado e o anterior deixa
   de valer. Se o técnico já encerrou o chamado (409 do painel, ou situação `RESOLVED`/`CLOSED`, ou 404 na
   situação), o pedido é fechado aqui e um novo é criado.
4. **Link conferido:** só aceitamos a página `/suporte` do próprio painel configurado, com o acesso depois do `#`.
   Qualquer outro endereço é recusado (502 `remoto_fora_do_ar`) e nada é aberto.
5. **O que vai para o painel (LGPD):** a referência estável da empresa (`id` da empresa, nunca documento), o nome
   da empresa e o nome e e-mail de quem pediu. Nunca dados de clientes finais, pedidos ou senhas.
6. **Segurança do acesso:** o técnico só entra com **duas autorizações** do cliente: a da página de suporte e o
   aceite na janela do RustDesk. Isso é do painel e do RustDesk; aqui fica a auditoria do pedido
   (`suporte.remoto_pedido`, com o número do chamado, sem o link).
7. **Erros do painel** viram mensagens simples: 404 (integração desligada lá), 401, 5xx e rede → 502
   `remoto_fora_do_ar`; 429 → `remoto_muitos_pedidos`; outros → 409 `remoto_recusado`.

## Configuração (servidor)

| Variável | Uso |
|---|---|
| `API_REMOTE_SUPPORT_URL` | `https://remoto.sysordemsistemas.com.br` |
| `API_REMOTE_SUPPORT_SECRET` | o mesmo segredo de `PRODUCT_INTEGRATIONS["sysordem-ecommerce"]` no painel (32+ caracteres) |

Sem as duas, `remote_ready=false` em `/support/channels` e o cartão não aparece. No painel é preciso cadastrar o
produto `sysordem-ecommerce` em `PRODUCT_INTEGRATIONS`. Segredo de servidor para servidor, nunca por chat ou Git.

## Consequências

- O cliente tem o mesmo suporte remoto dos outros produtos SysOrdem; o painel não muda.
- **Não verificado até homologar com o painel real:** os testes usam um painel falso.
