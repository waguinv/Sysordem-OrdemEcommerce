# apps/api — Núcleo SysOrdem (faixa A)

API FastAPI do monólito modular. Python 3.13, dependências com [uv](https://docs.astral.sh/uv/).

## Rodar com Docker (recomendado)
Na raiz do repositório: copie `.env.example` para `.env`, troque as senhas e rode `docker compose up --build`.
- `http://127.0.0.1:8000/health/live` — o processo está de pé.
- `http://127.0.0.1:8000/health/ready` — banco e Redis respondem (503 se algum falhar).
- `http://127.0.0.1:8000/docs` — documentação interativa.

## Servidor (produção)
Passo a passo em [`infra/deploy/README.md`](../../infra/deploy/README.md) (ADR-0033). Variável `API_*` vazia conta como ausente.

## Rodar checagens sem Docker
```
cd apps/api
uv sync
uv run ruff check . ; uv run ruff format --check . ; uv run mypy
uv run python -m pytest -q
```
O teste de integração (Postgres + Redis reais) só roda quando `API_DATABASE_URL` e `API_REDIS_URL` estão definidos — na CI sempre roda.

> **Windows com Controle de Aplicativo Inteligente:** a política pode bloquear executáveis/DLLs não assinados
> (`pytest.exe`, driver binário do Postgres). Use `python -m pytest` e rode a API pelo Docker.

## Banco e migrações
- Migrações (Alembic) ficam em `src/sysordem_api/migrations/versions/` — **só a faixa A cria**, em sequência.
- O serviço `migrate` do Compose aplica as migrações antes da API subir. Manualmente: `uv run python -m sysordem_api.migrate upgrade`.
- Nova migração: `uv run python -m sysordem_api.migrate revision -m "descricao"` (revise o arquivo gerado).

## Empresas e isolamento (ADR-0016)
- **Dois usuários no Postgres.** As migrações rodam como dono das tabelas (`API_MIGRATION_DATABASE_URL`). A API roda como `sysordem_app` (`API_DATABASE_URL`), sem superusuário e sem `BYPASSRLS`. O `/health/ready` falha (`rls: falhou`) se a API conectar com um usuário que ignora o RLS.
- **Migrações em etapa própria.** No Compose, o serviço `migrate` roda antes da API e só ele recebe a credencial do dono. Em staging/produção, faça o mesmo: um passo de deploy separado.
- **Banco criado antes da TEN-001** (volume antigo) ou **produção**: o papel `sysordem_app` nasce sem login. Defina a senha uma vez, como dono:
  `docker compose exec postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "ALTER ROLE sysordem_app LOGIN PASSWORD '<APP_DB_PASSWORD>'"`
  (ambiente local descartável: `docker compose down -v` recria tudo). Sem isso, a API fica *unhealthy*.
- **Toda tabela nova com `tenant_id`** chama `enable_tenant_isolation("tabela")` (de `sysordem_api.migrations.rls`) na migração, e ganha teste de acesso cruzado.
- **Rotas de negócio** dependem de `TenantDep` (`sysordem_api.tenants.deps`): exige sessão, empresa ativa e vínculo vigente, e liga o contexto do RLS para a requisição. Sem empresa ativa: 409 `sem_empresa_ativa`.
- Fluxo: `POST /api/v1/tenants` cria a empresa (o usuário vira dono e ela fica ativa); `GET /api/v1/me/tenants` lista; `PUT /api/v1/auth/active-tenant` troca a ativa.

## Papéis e permissões (ADR-0017)
- Papéis fixos por empresa: `dono`, `administrador`, `equipe`. O que cada um pode fazer está em `src/sysordem_api/tenants/permissions.py`.
- **Rota que exige permissão** declara a dependência: `ctx: Annotated[TenantContext, Depends(require_permission(Permission.X))]` (de `sysordem_api.tenants.deps`). Sem a permissão: 403 `sem_permissao`.
- **Permissão nova** entra no catálogo no mesmo PR das rotas que a usam, com teste negativo para o papel que não a tem.
- Regras de membros (`/api/v1/tenant/members`): só dono mexe em dono; a empresa nunca fica sem dono (409 `ultimo_dono`); qualquer membro pode sair.
- `GET /api/v1/me/permissions` serve só para a interface esconder opções; o backend confere de novo em cada rota.

## Auditoria (AUD-001)
- Tabela `audit_log`, **somente inclusão**: o papel da API só tem `SELECT` e `INSERT`, e um gatilho recusa `UPDATE`/`DELETE` de qualquer papel. Correção se faz com um novo registro, nunca editando o antigo (regra 9 do `CLAUDE.md`).
- Isolada por empresa com RLS, como as demais tabelas de negócio.
- **Como registrar:** `audit.record(db, tenant_id=..., actor=ctx.actor, action=AuditAction.X, entity_type=..., entity_id=..., changes=...)` (de `sysordem_api.audit.service`) **antes do commit da própria operação**. Se a operação voltar atrás, o registro volta junto.
- Cada registro guarda ator (`actor_user_id`), data (`occurred_at`), origem (`origin`: api, cli ou worker), `request_id` da requisição e, quando houver, o motivo (`reason`).
- `changes` leva só identificadores e valores de negócio (ex.: papel antes/depois). **Nunca** e-mail, nome de pessoa, senha ou token.
- Ação nova: acrescente em `AuditAction`, no formato `<entidade>.<fato no particípio>` (ex.: `estoque.ajustado`).
- Hoje são auditados: empresa criada e renomeada; papel de membro alterado; membro removido; membro saiu.

## Catálogo (CAT-001, ADR-0018)
- Tabelas: `catalog_attributes`, `catalog_attribute_values`, `catalog_categories`, `products`, `product_attributes`, `product_variants`, `product_variant_values` — todas com RLS.
- **FKs compostas `(tenant_id, id)`:** a checagem de FK do Postgres ignora o RLS; só a FK composta impede uma variante de apontar para valor ou categoria de outra empresa. Tabela nova que referencia o catálogo deve seguir o mesmo padrão.
- **Todo produto tem ao menos uma variante.** Estoque, preço e código de barras sempre por `product_variants.id`.
- **Código do produto** sequencial por empresa (trava a linha da empresa ao criar). **SKU** automático `<código>-<valor>-<valor>`; se já existir, ganha `-2`, `-3`…
- **Modelos de segmento** em `src/sysordem_api/catalog/templates.py`; aplicar copia para a empresa e é repetível.
- **Dinheiro** entra e sai como string decimal (`"59.90"`); número JSON é recusado com 422.
- Permissões: `catalogo.ver` (todos), `catalogo.editar` e `custos.ver` (dono e administrador). Sem `custos.ver`, `cost` vem `null`.
- Auditados: produto criado/alterado, variantes criadas, variante alterada (preço, custo, SKU, código de barras, situação).
- **Código interno (CAT-002, ADR-0026):** toda variante nasce com `internal_code`, um EAN-13 com prefixo `20`, que segue a sequência da empresa (`catalog/codes.py`). O contador `catalog_counters` só cresce (trigger), o banco não deixa mudar o código e a geração pula número já usado como código de barras. `GET /catalog/codes/{code}` acha a variante pelo código de barras ou pelo interno (leitor, câmera, digitação).

## Estoque (INV-001, ADR-0019)
- Tabelas: `stock_warehouses`, `stock_balances`, `stock_movements`, `stock_movement_items`, `stock_reservations`, `stock_reservation_items` — todas com RLS e FKs compostas `(tenant_id, id)`.
- **Ledger somente inclusão:** movimentos e itens não aceitam UPDATE/DELETE (REVOKE no papel da API e gatilho para qualquer papel). Erro se corrige com `POST /stock/movements/{id}/reverse`.
- **Invariante:** físico ≥ reservas ativas e não vencidas. Toda operação que reduz o disponível trava as linhas de `stock_balances` em ordem de variante antes de somar reservas; `CHECK on_hand >= 0` é a última barreira. Estoque negativo bloqueado sempre (decisão do responsável).
- **Idempotência:** `POST /stock/movements` exige `Idempotency-Key`; reenvio devolve o original (200), mesma chave com outro corpo dá 409.
- **Reservas** são funções do serviço (`stock.service.reserve/confirm/release/expire_due`), sem commit próprio: rodam na transação do pedido. Vencem sempre (padrão 30 min, máximo 7 dias); `confirm` lança `venda`.
- `stock.service.reconcile` compara saldo e ledger e só aponta divergências.
- Quantidade `NUMERIC(12,3)`, como string no JSON; unidades em peças (`un`, `par`, `cx`, `pct`) não aceitam fração.
- Permissões: `estoque.ver` e `estoque.entrada` (todos), `estoque.ajustar` (dono e administrador); `unit_cost` exige `custos.ver`.

## Preços (PRI-001, ADR-0020)
- Tabelas: `price_lists` e `price_list_items`, com RLS e FKs compostas `(tenant_id, id)`. O varejo continua sendo `product_variants.price`.
- **Lista `atacado`:** uma por empresa (índice único parcial), criada na primeira consulta, **inativa** e com `min_quantity = 6`. Ligada, vale para todos os itens quando o pedido soma o mínimo de peças (só unidades `un`, `par`, `cx`, `pct` contam).
- **Listas `personalizada`:** só valem quando `price_list_id` é enviado no cálculo (o vínculo com o cliente vem no CUS-001). Nome único por empresa, sem diferenciar maiúsculas. Lista não se apaga: fica `inativa`.
- **Cálculo:** `pricing.service.quote` (rota `POST /pricing/quote`) não grava nada e não olha permissão, para o pedido e a loja chamarem na própria transação. Prioridade por item: lista > atacado > varejo. Total da linha arredondado a centavos, meio para cima.
- Preços em lote (`PUT /price-lists/{id}/items`, até 500; `price: null` remove) são tudo ou nada e entram na auditoria com antes/depois.
- Permissões: `catalogo.ver` lê e calcula; `catalogo.editar` cria e altera listas e preços; custo só com `custos.ver`.
- `catalog/listing.py` reúne o que estoque e preços usam para listar variantes (opções da grade, ordem da grade, busca, cursor).

## Clientes e fornecedores (CUS-001, ADR-0021)
- Tabelas: `customers`, `customer_addresses` (até 5, um principal) e `suppliers`, com RLS e FKs compostas. Só o nome é obrigatório.
- **Documento** sem pontuação, validado (CPF, CNPJ numérico e alfanumérico — `parties/documents.py`) e único por empresa quando informado (índice parcial). O banco também confere o formato.
- **Dado pessoal por papel:** sem `clientes.documento` (equipe), o CPF sai mascarado (`***.456.789-**`) e não se troca documento já cadastrado; CNPJ sai inteiro. Fornecedores só para dono e administrador.
- **Auditoria sem dado pessoal:** `cliente.*` e `fornecedor.*` guardam só os nomes dos campos alterados.
- **Anonimização** (`POST /customers/{id}/anonymize`, só o dono): apaga dados pessoais e endereços, inativa e mantém o id; um CHECK no banco garante que anonimizado não guarda documento nem contato.
- O cálculo de preço aceita `customer_id` e usa a lista ativa do cliente (`parties.service.customer_price_list`).
- Anonimizar espera os pedidos em andamento (409 `cliente_com_pedido_em_andamento`) e apaga a cópia pessoal dos pedidos do cliente (ADR-0022).

## Pedidos (ORD-001, ADR-0022)
- Tabelas: `orders` (com cópia do cliente e do endereço), `order_items` (cópia de SKU, nome, grade, preço e custo ao fechar), `order_events` (histórico) e `order_settings` (prazos, limite de desconto e numerador), todas com RLS e FKs compostas.
- **Estados** em `orders/states.py` (puro, com testes): `rascunho → aguardando_pagamento → confirmado → em_separacao → embalado → despachado → entregue`, `cancelado`. Retirada pode ir direto para `entregue`.
- **Rascunho** não reserva e recalcula o preço a cada leitura. **Fechar** calcula pelo serviço de preços, confere desconto (equipe até o limite da empresa, padrão 10%) e custo (abaixo do custo só o dono), copia tudo e reserva o estoque (`source_type = "pedido"`).
- **Confirmar** baixa a reserva (`venda`); **cancelar** libera a reserva ou estorna a venda (`stock.service.reverse_sale`), sempre com motivo.
- **Prazo:** loja 30 min, balcão/WhatsApp/manual 24 h (configurável). Qualquer acesso aplica o vencimento antes; `orders.service.expire_due` serve ao worker (agendamento pendente).
- **Número** sequencial por empresa (`order_settings.last_number`, travado na transação). `POST /orders` exige `Idempotency-Key`.
- CHECKs no banco: conta do total, cópia completa dos itens, pedido fechado com reserva, pago com forma de pagamento.

## Mensagens por WhatsApp (MSG-001, ADR-0027)

- **Modo `link` (wa.me):** nada é enviado sozinho. `GET /orders/{id}/whatsapp` devolve o texto do pedido (itens, total, situação) montado no servidor (`messaging/templates.py`), em nome da marca publicada ou da empresa, e o link que abre a conversa com o cliente. 409 `cliente_sem_telefone` se o pedido não tem telefone.
- **WhatsApp da loja** em `messaging_settings` (RLS; `GET/PATCH /messaging-settings`, `empresa.editar`). A auditoria registra só "alterado"/"removido", nunca o número.
- **Adaptadores** em `messaging/provider.py`: a API oficial do WhatsApp Business entra como outro modo depois de homologada.

## Pagamentos (PAY-001 e PAY-002, ADR-0023 e ADR-0029)
- **Cada loja escolhe o provedor** que recebe o dinheiro. Os provedores ficam em `payments/registry.py` (só aparecem os que a plataforma configurou); a interface única está em `payments/provider.py`. Mercado Pago (`payments/mercadopago.py`, API de Orders) é o primeiro: Pix e cartão de crédito.
- **Provedor novo** (Asaas, Pagar.me, Efí, Stripe…): escrever o adaptador com a interface, acrescentá-lo em `make_providers`, liberar o nome nos CHECKs de `payments`/`payment_accounts` (migração nova) e escrever os testes do adaptador com HTTP simulado. Rotas e tabelas não mudam.
- **Conectar** é em 1 clique (OAuth com PKCE): `POST /payments/account/connect` devolve o endereço do provedor; a volta em `/payments/{provider}/callback` confere o `state` (Redis, 10 min, uso único) e a sessão, e grava os tokens **cifrados** (AES-256-GCM, chave `API_PAYMENTS_KEY`, amarrados à empresa e ao campo). Só o dono conecta.
- **Cobrança Pix** do pedido (`POST /orders/{id}/payments`): uma pendente por pedido (índice único), valor = total, vence com o pedido. Cada cobrança guarda o provedor e a conta que a criou (`account_ref`).
- **Cartão de crédito** (`method: cartao_credito`, ADR-0029): o navegador gera o token no formulário seguro do provedor com a chave pública da conta (`GET /payments/checkout-config`); a API recebe só token, bandeira e parcelas (1 a 12) e nunca grava o token. Aprovado confirma o pedido na hora; recusado fica `falhou` com `failure_reason`; em análise fica `pendente` até o webhook. O id da cobrança vem do token (mesmo token = mesma cobrança). 5 recusas no pedido bloqueiam novas tentativas. Cartão aprovado cancela o Pix pendente; se o Pix for pago mesmo assim, é devolvido sozinho. Recusa do Mercado Pago chega como HTTP 402 com a order no corpo. **Não testado no sandbox.**
- **Webhook** `/webhooks/{provider}`: assinatura conferida (janela de 5 min), repetição ignorada (`payment_webhook_events`), e a cobrança é **consultada no provedor** antes de confirmar o pedido. Sem empresa no contexto, o webhook acha a cobrança pela política de RLS `consulta_webhook` (só a linha avisada).
- **Cancelar pedido pago** marca a cobrança `estorno_solicitado` na mesma transação e pede a devolução depois do commit; se falhar, `POST /orders/{id}/payments/{pid}/refund` repete. Pago depois de cancelado: devolve sozinho.
- **Variáveis** (sem elas, pagamentos ficam indisponíveis e o resto funciona): `API_PAYMENTS_KEY` (32 bytes em base64, gerar com `python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`), `API_PAYMENTS_RETURN_URL` (tela do painel), `API_MP_CLIENT_ID`, `API_MP_CLIENT_SECRET`, `API_MP_WEBHOOK_SECRET`, `API_MP_REDIRECT_URI` (`https://<api>/api/v1/payments/mercadopago/callback`, igual ao cadastrado no Mercado Pago).
- **Não testado no sandbox do Mercado Pago ainda** (ADR-0009): depende de a SysOrdem criar a aplicação de teste. Os testes usam um provedor falso com os formatos da documentação.

## Expedição: separação e conferência (FUL-001 parte A, ADR-0030)
- **Tarefa automática:** confirmar o pedido (à mão, Pix ou cartão) cria a tarefa de separação na mesma transação (`fulfillment/hooks.py`), uma por pedido.
- **Fila** (`GET /fulfillment/tasks?stage=separar|conferir|decidir`): retirada primeiro, depois a confirmação mais antiga.
- **Leitura** (`POST /fulfillment/tasks/{id}/scans`): EAN, código interno ou SKU de um item da tarefa; serve para separar e para conferir. Código errado ou quantidade a mais: 409, e a leitura fica gravada em `fulfillment_scans`. Leitura obrigatória por loja (`/fulfillment-settings`); desligada, `items/{id}/confirm` confirma sem ler.
- **Uma pessoa por vez:** começar a separar/conferir atribui a tarefa; outra pessoa só com `take_over: true` (auditado). Trava sempre pedido e depois tarefa.
- **Falta:** registrada com motivo; o estoque não muda até o gestor decidir (`/decision`): `aguardar_reposicao` (volta a separar) ou `cancelar_pedido` (cancela pelas regras do pedido e lança saída do que faltou, origem `divergencia`).
- **Conferência e volumes:** só fecha volumes (1 a 20, peso e medidas opcionais) com 100% conferido; o pedido vai para `embalado`. Divergência na conferência: `return-to-picking`.
- O avanço manual para `em_separacao`/`embalado` é recusado (`use_a_expedicao`) quando há tarefa aberta; retirada entregue direto e cancelamento fecham a tarefa.
- **Romaneio (parte B, ADR-0031):** `/fulfillment/manifests` abre a lista de uma transportadora/entregador; ler o código do volume (`<número do pedido>-<volume>`) coloca o pedido. Confirmar a saída exige todos os volumes lidos e leva os pedidos para `despachado`. Um volume só fica em um romaneio ativo; cancelar o romaneio solta os volumes.
- **Código de retirada:** embalar um pedido de retirada gera 6 dígitos (`pickup_code` na tarefa). `POST /fulfillment/pickups` com o código entrega o pedido; tentativa errada fica na auditoria. Não é senha: fica legível para a loja reenviar.
- Com a tarefa embalada, o avanço manual para `despachado`/`entregue` é recusado (`use_a_expedicao`); cancelar o pedido embalado tira do romaneio aberto e invalida o código.

## Frete: conexão e cotação (SHP-001 parte A, ADR-0032)
- **Conectar o Melhor Envio** em 1 clique (OAuth): `POST /shipping/account/connect` e volta em `/shipping/melhorenvio/callback` (state de uso único no Redis, sessão conferida). Tokens cifrados com `API_PAYMENTS_KEY` em campo próprio (`frete:*`); renova sozinho quando faltam 7 dias. Só o dono conecta. Permissões pedidas: `shipping-calculate` e `users-read`.
- **Origem:** CEP em `/shipping-settings` (`empresa.editar`).
- **Cotar:** `POST /shipping/quotes` (CEP de destino e volumes) ou `GET /orders/{id}/shipping-quotes` (CEP do pedido e volumes fechados na expedição, com peso e medidas). Só consulta: não grava nada nem gasta saldo. Etiqueta é a parte B, depois do sandbox.
- **Variáveis** (sem elas, frete indisponível e o resto funciona): `API_ME_CLIENT_ID`, `API_ME_CLIENT_SECRET`, `API_ME_REDIRECT_URI` (`https://<api>/api/v1/shipping/melhorenvio/callback`, igual ao cadastrado no aplicativo do Melhor Envio), `API_ME_API_URL` (padrão: sandbox), `API_ME_USER_AGENT` (nome da aplicação e e-mail de suporte, exigido pelo Melhor Envio), `API_SHIPPING_RETURN_URL` (tela do painel).
- **NÃO verificado no sandbox** ainda: nada de frete está declarado pronto antes disso.

## Formas de entrega por empresa (SHP-002, ADR-0034)
- **Cada loja escolhe o que oferece** em `GET/PUT /delivery-settings` (`empresa.editar`): retirada (instruções e prazo), entrega própria, transportadora (serviços escolhidos, acréscimo e dias a mais) e frete grátis a partir de um valor (entrega própria e/ou a transportadora mais barata). Empresa nova começa com tudo desligado.
- **Entrega própria por faixas de CEP** em `/delivery-zones` (até 100; faixas ativas não se cruzam: 409 `faixa_sobreposta`).
- **Serviços da transportadora conectada** em `GET /delivery-settings/carrier-services` (Melhor Envio: `GET /api/v2/me/shipment/services`, só leitura).
- **Opções para o checkout** em `POST /delivery-options` (`pedidos.criar`): CEP, subtotal e volumes (ou o pacote padrão). Preço e frete grátis calculados no servidor. Problema na transportadora não é erro: as opções dela somem e `carrier_status` diz o motivo.
- Migração 0019 (`delivery_settings`, `delivery_zones`, com RLS). **NÃO verificado no sandbox:** a lista de serviços do Melhor Envio.

## PDV: caixa e venda rápida (POS-001, ADR-0035)
- **Um caixa aberto por empresa** em `/pos/session`: abrir com troco inicial, `POST /pos/session/movements` para sangria e suprimento (com motivo e `Idempotency-Key`) e `POST /pos/session/close` com o dinheiro contado e o id do caixa (reenvio devolve o mesmo fechamento).
- **Fechamento cego:** esperado, diferença e totais por forma só aparecem para quem tem `caixa.conferir` (dono e administrador). A equipe tem `caixa.operar`. Histórico em `GET /pos/sessions`.
- **Venda rápida** em `POST /pos/sales` (`Idempotency-Key`): uma transação cria o pedido de balcão, aplica preço, desconto e custo do pedido (ADR-0022), baixa o estoque, marca como entregue e lança as formas de pagamento no caixa. Aceita até 5 formas. No dinheiro vai o valor entregue pelo cliente, e o troco é calculado (`pos/service.py:settle`). A forma do pedido vira `misto` quando há mais de uma.
- **Cancelar venda** (`pedidos.cancelar`) só enquanto o caixa da venda estiver aberto: estorno no estoque e no caixa. Depois disso, vira devolução (P1).
- O recibo não fiscal sai de `GET /pos/sales/{order_id}`.
- Migração 0020 cria `cash_sessions`, `pos_sales` e `cash_movements`, com RLS. Os movimentos só se acrescentam.

## Financeiro: contas a pagar e a receber (FIN-001, ADR-0046)
- **Conta** em `POST /finance/entries` (`Idempotency-Key`): a pagar (com fornecedor opcional) ou a receber (com cliente opcional), categoria do mesmo tipo e de 1 a 36 parcelas na ordem do vencimento. O valor da conta é a soma das parcelas e não muda depois.
- **Agenda** em `GET /finance/installments`: parcelas por vencimento, com filtro por tipo, situação (`abertas`, `vencidas`, `pagas`, `canceladas`, `todas`), período e busca. Resumo em `GET /finance/summary`.
- **Baixa** em `POST /finance/installments/{id}/payments` (`Idempotency-Key`): pode ser parcial, não passa do que falta nem tem data futura; a parcela trava durante a baixa.
- **Estorno** em `POST /finance/payments/{id}/reverse` (motivo): lançamento novo, uma vez por baixa. **Cancelar conta** (motivo) só sem pagamento em vigor. Nada se apaga; tudo vai para a auditoria.
- Permissões `financeiro.ver`, `financeiro.lancar` e `financeiro.estornar`: dono e administrador. A equipe não vê o financeiro.
- Migração 0028 cria `finance_categories`, `finance_entries`, `finance_installments` e `finance_payments`, com RLS e verificações de coerência no banco.

## Automações para o n8n (AUT-001, ADR-0036)
- A empresa liga os avisos em `PUT /automation-settings` (`empresa.editar`): eventos, e-mail que recebe, limite de estoque baixo e hora do resumo do dia (Brasília). Começa desligado.
- `pedido.novo` (pedido fechado ou venda do PDV) e `pagamento.confirmado` entram na caixa de saída (`automation_events`) **na mesma transação** da venda: se a venda falhar, o aviso some junto.
- O worker (trava própria `worker:automacoes`), a cada rodada:
  - procura **estoque baixo**: avisa só quando a variante cruza o limite e avisa de novo depois que ela subir e cair outra vez;
  - monta o **resumo do dia** uma vez por dia, a partir da hora escolhida;
  - **entrega** os pendentes por `POST` em `API_AUTOMATION_WEBHOOK_URL`.
- A assinatura vai no cabeçalho `X-Ordem-Assinatura` como `sha256=` + HMAC-SHA256 de `API_AUTOMATION_SECRET` sobre `"{X-Ordem-Timestamp}.{corpo}"`.
- Falhou: tenta de novo em 1, 2, 4… minutos (no máximo 1 hora entre tentativas). Depois de 24 h, o evento fica `falhou`. Sem endereço ou segredo, os pendentes viram `falhou` e o teste (`POST /automation-settings/test`) responde 409.
- Os eventos não levam nome, documento, telefone nem endereço de cliente. `GET /automation-events` mostra as últimas entregas. Os entregues há mais de 30 dias saem da fila.
- Migração 0021 cria `automation_settings`, `automation_events` e `automation_low_stock`, com RLS.

## Suporte padrão SysOrdem: chamados (SUP-001 parte A, ADR-0037)
- Qualquer membro abre chamado em `POST /support/tickets` (até 10 por hora). Quem tem `empresa.editar` vê os chamados da empresa toda; os demais, só os seus. `GET /support/channels` diz se a Central está ligada e traz o link do WhatsApp do suporte.
- Sem `API_SUPPORT_CENTRAL_URL` e `API_SUPPORT_CENTRAL_SECRET` (32+ caracteres), abrir chamado responde 409 `central_indisponivel`.
- O chamado é a própria caixa de saída (`support_tickets`). O worker (trava `worker:suporte`) envia `POST {central}/v1/tickets` no contrato `sysordem.support.ticket/v1`, assinado com `X-SysOrdem-Signature: sha256=HMAC("<ts>.<corpo>")`, `Idempotency-Key` = id do chamado. `201`/`409` = enviado; `408`, `429`, `5xx` e rede tentam de novo em 1, 2, 4… até 60 min (12 tentativas); outro `4xx` marca `falhou`.
- A Central devolve situação e resposta em `POST /support/central/events` (público, assinado com o mesmo segredo, janela de 300 s, idempotente pelo `event_id`). A política `consulta_central` deixa o aviso enxergar só o chamado informado, para achar a empresa.
- Sai da plataforma só: empresa (nome e `slug`), quem pediu, tela, versão e relato. Urgente vai com o prefixo `Urgente:` no relato.
- Migração 0022 cria `support_tickets` e `support_central_events`, com RLS.

## Suporte remoto (SUP-001 parte B, ADR-0038)
- `POST /support/remote` (qualquer membro) pede ao SysOrdem Remote Support o link da página de suporte (contrato `sysordem.remote.support-request/v1`, assinado com `API_REMOTE_SUPPORT_SECRET`). O técnico só entra com a autorização na página e o aceite no RustDesk.
- O link não é guardado nem vai para log ou auditoria. `remote_support_requests` guarda só o pedido, o número do chamado e as datas. Pedido aberto há menos de 8 h é reaproveitado; chamado encerrado pelo técnico (409 ou situação `RESOLVED`/`CLOSED`) fecha o pedido e abre outro.
- Link aceito só se for a página `/suporte` do próprio painel, com o acesso depois do `#`.
- `GET /support/remote/status` diz se o técnico pediu acesso (consultar no máximo a cada 15 s, com a tela visível). `remote_ready` em `/support/channels` diz se o cartão aparece.
- Sem `API_REMOTE_SUPPORT_URL` e `API_REMOTE_SUPPORT_SECRET`: 409 `remoto_indisponivel`. Painel fora do ar: 502 `remoto_fora_do_ar`.
- Migração 0023 cria `remote_support_requests`, com RLS.

## Marca por empresa (BRD-001, ADR-0025)
- Rascunho (`PUT /brand/draft`) → prévia dos tokens (`GET /brand`) → publicar (`POST /brand/publish`). Cada publicação é uma versão imutável; restaurar publica de novo uma versão antiga.
- Os tokens saem de `brand/colors.py`: texto sobre a cor da marca (branco ou preto), contraste automático (links ≥ 4,5:1 e foco ≥ 3:1 contra o fundo; a cor corrigida aparece em `adjustments`) e cores de status fixas.
- Imagens (`POST /brand/assets?kind=`, corpo = a imagem): só PNG, JPEG e WebP até 2 MB. O tipo vale pelo conteúdo, as medidas são conferidas antes de decodificar e a imagem é regravada sem metadados (`brand/images.py`).
- Os arquivos ficam no armazenamento S3 (`storage.py`), com chave `tenants/{empresa}/brand/{id}.{ext}`, e passam pela API. Variáveis: `API_STORAGE_ENDPOINT_URL` (vazio = AWS), `API_STORAGE_BUCKET`, `API_STORAGE_REGION`, `API_STORAGE_ACCESS_KEY`, `API_STORAGE_SECRET_KEY`. Sem bucket, o envio responde 503 e o resto funciona. O bucket precisa existir antes. No Docker Compose isso já vem pronto: o serviço `storage` (SeaweedFS, porta 8333 só em 127.0.0.1) guarda os arquivos e o `storage-init` cria o bucket antes de a API subir.
- O papel da API não altera nem apaga versões publicadas e imagens (migração 0011).

## Worker (WRK-001, ADR-0024)
- Processo à parte, mesmo código e mesma configuração da API: `uv run python -m sysordem_api.worker` (no Docker: `python -m sysordem_api.worker`).
- A cada `API_WORKER_INTERVAL_S` segundos (padrão 60) roda `jobs.expire_due`: cancela os pedidos com prazo vencido (libera a reserva e cancela o Pix pendente) e marca como vencidas as reservas que passaram da validade, empresa por empresa, com o RLS da empresa.
- Vários workers no ar rodam uma vez só por intervalo (trava `worker:vencimentos` no Redis).
- Na mesma rodada, as automações (ADR-0036) rodam com a trava `worker:automacoes` e o envio dos chamados de suporte (ADR-0037) com a trava `worker:suporte`.
- A lista de empresas vem da política `empresas_rotina` (migração 0010): só leitura de `tenants`, e só na transação que liga `app.rotina_sistema`.
- Sem o worker no ar, nada quebra: abrir o pedido ou a lista já aplica o vencimento.

## Login (ADR-0015)
- Criar o primeiro usuário (a senha é pedida no terminal, mínimo 10 caracteres):
  `docker compose exec api python -m sysordem_api.cli criar-usuario --email voce@exemplo.com --nome "Seu Nome"`
- Entrar: `POST /api/v1/auth/login` com o cabeçalho `X-Requested-With: sysordem`. A sessão fica num cookie HttpOnly.
- No Compose local o cookie não usa `Secure` (não há HTTPS); staging e produção recusam essa configuração.

## Verificação em duas etapas (FND-003, ADR-0039)
- Código de 6 dígitos de aplicativo autenticador (TOTP), ativado pela própria pessoa em `/me/mfa`
  (`setup` → QR Code, `confirm` → liga e devolve 10 códigos de recuperação, mostrados uma vez).
- Com ela ligada, o login responde **202** sem cookie e termina em `POST /auth/mfa/verify`.
- `pagamentos.configurar`, `membros.gerenciar` e `clientes.anonimizar` exigem a segunda etapa:
  403 `mfa_obrigatorio` com `details.acao` = `ativar` ou `entrar_de_novo`.
- Segredo cifrado com `API_PAYMENTS_KEY`; sem ela, ativar responde 409 `mfa_indisponivel`.
- Perdeu celular e códigos: depois de o suporte confirmar a identidade, no servidor
  `./compose.sh exec api python -m sysordem_api.cli desligar-mfa --email <e-mail>`.

## Registros (SEC-001, parte B)
- Em `staging` e `production`, API e worker escrevem **uma linha JSON por registro** na saída padrão
  (`observability.py`): `em`, `nivel`, `origem`, `msg` e só os campos `metodo`, `rota`, `status`, `ms`
  e `request_id`. Outros campos passados em `extra=` são descartados.
- **Uma linha por requisição**, com a rota modelo (`/products/{product_id}`). Sem IP, consulta, corpo,
  cabeçalhos ou usuário. Erro 5xx ou mais de 2 s sai como `WARNING`. As checagens de saúde só aparecem
  quando falham. O registro de acesso do uvicorn fica desligado (`--no-access-log`).
- O `request_id` é o mesmo do cabeçalho `X-Request-ID` e da tela de erro: é ele que liga a reclamação
  do cliente à linha do registro.

## Planos e cobrança pela Central (SUB-001, ADR-0040)
- **Teste grátis:** empresa criada pelo cadastro nasce no plano `teste` por 14 dias, sem tolerância.
  Uma empresa em teste por dono (409 `teste_ja_usado`).
- **Situação** calculada (`plans/service.py`): `ACTIVE`, `GRACE` (venceu, na tolerância) e `BLOCKED`.
  Bloqueada, só os cadastros novos param (402 `assinatura_bloqueada`); a loja segue vendendo.
- **Limites** (`produtos`, `usuarios`, `pedidos_mes`, `ia_fotos_mes`) e **recursos** (`pagamentos_online`,
  `frete_integrado`, `automacoes`, `pdv`, `atacado`) vêm da tabela `plans`. O limite só recusa o que
  aumenta o uso (402 `limite_do_plano`); recurso fora do plano: 402 `recurso_fora_do_plano`.
- **Suspensão** pela Central: 403 `empresa_suspensa` para todos da empresa.
- **API da Central** `/api/central/v1` (`plans/central.py`, contrato `sysordem.product.admin/v1`):
  só de dentro do servidor, assinada com `API_CENTRAL_ADMIN_SECRET`. Descrita em
  `docs/integracao/central-admin.md`; fora do OpenAPI público.

## Convites e nova senha (FND-004, ADR-0028)

- **E-mail por SMTP genérico** (`mailer.py`): `API_SMTP_HOST`, `API_SMTP_PORT` (587), `API_SMTP_SECURITY` (`starttls`, `ssl` ou `none`), `API_SMTP_USER`, `API_SMTP_PASSWORD`, `API_EMAIL_FROM` e `API_APP_BASE_URL` (endereço do app web nos links; em produção `https://lojavirtual.sysordemsistemas.com.br`). Sem host, nada é enviado: o convite sai com `email_sent=false`. Provedor de produção: Brevo, plano gratuito (ADR-0028).
- **Tokens de uso único** (256 bits, só o hash no banco). O link leva o token no fragmento (`/convite#token=…`, `/nova-senha#token=…`) e o app devolve no corpo, nunca na URL da API.
- **Convite** (`tenant_invites`, RLS + política `consulta_convite` que só mostra a linha do token): 7 dias; reenviar cancela o anterior; só dono convida dono. Aceita quem tem o e-mail convidado: logado, ou criando a conta na hora.
- **Nova senha** (`password_resets`): 202 sempre (não revela contas), link de 1 hora, e a troca encerra todas as sessões. Limite por IP e por e-mail (`API_ACCESS_MAX_PER_IP`, `API_ACCESS_MAX_PER_EMAIL`).
- **Auditoria e logs sem e-mail nem token.**

## Configuração
Para rodar a API **fora** do Docker, crie `apps/api/.env` com `API_DATABASE_URL` e `API_REDIS_URL` (o `.env` da raiz é do Compose e não tem essas variáveis).
Variáveis com prefixo `API_` (ver `src/sysordem_api/config.py`). URLs com senha são `SecretStr` e nunca vão para logs.

## Cadastro de produto por foto com IA (AI-001, ADR-0041)
- `POST /api/v1/ai/product-draft` recebe a foto (JPG, PNG ou WebP, até 5 MB) e devolve um **rascunho**: nada
  entra no catálogo e a foto não é guardada. Preço e custo nunca vêm da IA.
- A foto é regravada no servidor (sem metadados, até 1568 px) e vai ao **Claude Haiku 5.5** pelo adaptador
  `ai/provider.py` (SDK oficial `anthropic`), com esforço baixo, saída estruturada e instruções fixas com cache.
- **Limite por empresa:** `ia_fotos_mes` do plano (30 no teste, 300 no padrão), contando só os rascunhos
  entregues. **Teto da plataforma:** `API_AI_MONTHLY_BUDGET_USD` (padrão 20) somando todas as empresas no mês,
  na tabela `ai_platform_months`; passou, 503 `ia_indisponivel` até o dia 1º.
- Custo por chamada em `ai_usage` (tokens e micro-dólares), sem foto nem resposta. Sem `API_ANTHROPIC_API_KEY`,
  a IA fica indisponível e `GET /api/v1/ai/usage` responde `available: false`.
- Os testes usam um provedor falso e um transporte HTTP falso: **nenhum teste chama a Anthropic**.
