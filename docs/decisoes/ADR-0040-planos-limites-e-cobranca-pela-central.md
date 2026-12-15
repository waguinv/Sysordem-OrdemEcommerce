# ADR-0040 — Planos, limites e cobrança pela Central SysOrdem

- **Situação:** aceita
- **Data:** 15/12/2026
- **Tarefa:** SUB-001 (faixa A)
- **Especificação:** `02_PRD_REQUIREMENTS.md` §12 (planos, assinaturas, teste, cobrança, entitlements, limites, bloqueio
  gradual), `08_ECOMMERCE_SPEC.md` ("recursos controlados por plano", mesmo motor para todos), `04_DOMAIN_MODEL.md`
  (Plan, PlanEntitlement, Subscription, UsageCounter). Regras 4 e 5 do `CLAUDE.md`.
- **Padrão SysOrdem seguido:** contrato `sysordem.product.admin/v1`, o mesmo do Concursos e do Remote Support
  (`docs/integracao/central-admin.md` e ADR-007 do Remote Support).

## Contexto

Os produtos SysOrdem são vendidos e cobrados pela **Central SysOrdem** (proposta → contrato → cobrança mensal pelo
Asaas). Cada produto expõe uma API de administração assinada; a Central cria a empresa, define plano e prazo, dá
tolerância, bloqueia e suspende. O produto não fala com o Asaas nem guarda dado de pagamento. Hoje a loja não tem
plano nenhum: qualquer pessoa logada cria uma empresa e usa tudo, sem prazo.

## Decisões do dono (15/12/2026)

1. **Cadastro aberto com teste grátis de 14 dias.** A pessoa se cadastra e cria a empresa sozinha (como hoje). Ao
   fechar contrato, a Central assume a cobrança da empresa que já existe.
2. **Atraso não tira a loja do ar.** Depois da tolerância, a loja virtual continua vendendo para os clientes finais;
   no painel, ficam bloqueados só os **cadastros novos** até o pagamento.
3. **Teste grátis de 14 dias.**

## Decisão

1. **Planos em tabela, editados pela Central.** `plans` (código, nome, limites e recursos). O preço fica na Central.
   Plano nenhum é apagado. A migração cria dois planos, **sem limites e com todos os recursos**, para nada mudar até o
   dono configurar na Central:
   - `teste` — o do cadastro aberto;
   - `padrao` — o de quem já existe na migração e o padrão da Central ao criar empresa.
2. **Limites** (`null` = sem limite): `produtos` (produtos ativos), `usuarios` (membros da empresa) e `pedidos_mes`
   (pedidos criados no mês). **O limite só recusa o que aumenta o uso** (cadastrar produto, convidar ou adicionar
   membro, criar pedido acima do mês). Nada em andamento é cortado. Pedido da loja virtual nunca é recusado por limite
   (decisão 2); o limite de pedidos vale para o pedido criado pelo painel e pelo PDV.
3. **Recursos (entitlements)**: lista de chaves fixas no código; o plano diz quais tem. Primeiras chaves, ligadas a
   módulos que já existem: `pagamentos_online` (conectar Mercado Pago), `frete_integrado` (conectar Melhor Envio),
   `automacoes` (n8n), `pdv` (abrir caixa), `atacado` (regras de preço atacado). Sem o recurso: 402
   `recurso_fora_do_plano` **só ao ligar ou criar**; o que já está ligado continua funcionando até a Central mudar de
   ideia. Novas chaves entram com o módulo (ex.: `dominio_proprio`, `cupons`).
4. **Situação da cobrança** (calculada, nunca enviada pelo navegador):
   - `ACTIVE` — sem prazo, ou dentro do prazo (`acesso_ate`);
   - `GRACE` — venceu, mas está na tolerância (`tolerancia_dias`, padrão 7); tudo funciona, com aviso no painel;
   - `BLOCKED` — passou da tolerância, ou a Central bloqueou.
   Com `BLOCKED` o painel recusa com **402 `assinatura_bloqueada`**: cadastrar produto, convidar ou adicionar membro,
   ligar integração (pagamentos, frete, automações) e criar empresa nova pelo mesmo dono. **Continuam:** a loja
   virtual vendendo, pedidos e pagamentos chegando, estoque, expedição, PDV, ver e exportar.
5. **Suspensão administrativa** (`status = SUSPENDED`, fim de contrato, abuso ou pedido do cliente) é diferente da
   cobrança: ninguém entra no painel da empresa (403 `empresa_suspensa`) e a loja virtual sai do ar. Dados preservados.
6. **Teste grátis:** a empresa criada pelo cadastro nasce no plano `teste`, com `acesso_ate` = hoje + 14 dias e
   tolerância 0. Acabou o teste sem contrato: `BLOCKED` (a loja segue vendendo, decisão 2). **Cada pessoa tem no
   máximo uma empresa em teste** como dona (409 `teste_ja_usado`), para o teste não virar uso gratuito sem fim.
7. **API de administração para a Central** (`/api/central/v1`, contrato `sysordem.product.admin/v1`):
   - assinatura `sha256=` HMAC de `<ts>.<nonce>.<MÉTODO> <caminho?consulta>.<operador>.<corpo>` com
     `API_CENTRAL_ADMIN_SECRET` (32+), janela de 300 s, nonce de uso único (Redis), operador auditado, erros
     `{"erro": "..."}`;
   - **só de dentro do servidor**: o nginx devolve 404 para `/api/central/`, e a API recusa a chamada que passou
     pelo nginx (com `X-Forwarded-For` ou `X-Real-IP`). A Central chama `http://127.0.0.1:<porta da API>`;
   - rotas: `GET /resumo`, `GET /empresas`, `GET /empresas/{slug}`, `POST /empresas` (cria empresa e convida o
     primeiro dono; com e-mail que já tem conta, só vincula), `POST /empresas/{slug}/acesso`
     (`definir`, `somar`, `tolerancia`, `bloquear`, `sem-prazo`), `POST /empresas/{slug}/situacao`,
     `GET/PUT /planos`, `GET /auditoria`;
   - **A Central nunca lê dados de clientes finais, pedidos ou produtos**: só a empresa contratante, o plano, a
     situação e contagens de uso;
   - perfis da Central conferidos aqui, como no Remote Support;
   - **o primeiro dono recebe convite** (ADR-0028), não senha temporária: a resposta traz `senha_temporaria: null` e o
     `convite_url` para o operador entregar uma vez, por canal seguro. Dono precisa da verificação em duas etapas para
     as ações sensíveis (ADR-0039).
   - Essa API **não entra no contrato OpenAPI público** (`include_in_schema=False`): não é da faixa B. Fica descrita
     em `docs/integracao/central-admin.md`.
8. **Para o painel:** `GET /tenant/plan` (qualquer membro) devolve plano, situação, prazo, dias restantes do teste,
   limites, uso e recursos, para a faixa B mostrar o aviso (amarelo na tolerância, vermelho no bloqueio) e o "fale com
   a SysOrdem para mudar de plano". Erros novos: 402 `assinatura_bloqueada`, 402 `limite_do_plano`
   (com `details.limite`, `details.uso`, `details.maximo`), 402 `recurso_fora_do_plano` (`details.recurso`), 403
   `empresa_suspensa`, 409 `teste_ja_usado`.
9. **Auditoria:** as ações da Central vão para o `audit_log` da empresa com origem `central` e o operador
   (usuário, nome e perfil da Central) em `changes`; `GET /auditoria` lê só essas.

## Consequências

- O dono decide preço, limites e recursos na Central; o produto só aplica. Mudar de plano é uma chamada.
- O código da loja é o mesmo para todos os planos (regra 4); nenhum `if plano == ...` fora do módulo de planos.
- Sem a Central configurada (`API_CENTRAL_ADMIN_SECRET` vazio), a API de administração responde 503 e nada muda.
- **Na Central (repositório `central-sysordem`, trabalho separado):** cliente `ecommerceAdmin` no padrão do
  `remoteAdmin`, tela do produto e ligação com contrato e Asaas. Cobrança real só com aprovação explícita do dono.
- Migração nova: acrescenta colunas com valor padrão em `tenants` (empresas existentes ficam `padrao`, sem prazo,
  `ACTIVE`) e a tabela `plans`. Não apaga nem transforma dados.

## Alternativas descartadas

- **Só pela Central (sem cadastro aberto):** decisão 1 do dono.
- **Tirar a loja do ar no atraso:** decisão 2 do dono; prejudica o cliente final e a imagem da loja.
- **Cobrança direta no produto (Asaas aqui):** duplicaria o que a Central já faz para todos os produtos.

## Implementação (parte 2, 15/12/2026)

- **Migração 0025** (só acrescenta): tabela `plans` com `teste` e `padrao` sem limites e com todos os
  recursos; em `tenants`, `plan_code`, `status`, `trial`, `access_until`, `grace_days`,
  `blocked_by_central` e `contract_ref` (as empresas existentes ficam `padrao`, `ACTIVE`, sem prazo);
  tabela `central_audit_log`; origem `central` na auditoria das empresas. A descida recusa se já
  houver registro da Central na auditoria (imutável).
- **Regras** em `plans/service.py`, chamadas nas rotas depois da permissão:
  - produto: criar (cobrança em dia + limite) e reativar (limite);
  - convite: cobrança em dia + limite de usuários (convites pendentes contam); aceite confere de novo;
  - pedido do painel e venda do PDV: limite de pedidos no mês;
  - abrir caixa: recurso `pdv`; listas de preço (criar, alterar, gravar preços): recurso `atacado`;
  - conectar pagamentos e frete, ligar automações: recurso + cobrança em dia (desligar é livre);
  - criar empresa: teste grátis, uma em teste por dono, e não abre outra com uma bloqueada.
- **API da Central** em `plans/central.py`. A lista de empresas usa a política de leitura
  `empresas_rotina` (só `tenants`, ADR-0024); contagens e escritas rodam com o RLS de cada empresa.
- **Ainda não feito:**
  - a loja virtual pública ainda não existe na API; quando existir, deve sair do ar com a empresa
    `SUSPENDED` (e só com ela);
  - o limite é conferido antes de gravar, sem trava: dois cadastros no mesmo instante podem passar
    um a mais (aceitável para limite comercial);
  - o reenvio de um pedido com a mesma `Idempotency-Key` no limite exato recebe 402 em vez do
    pedido original;
  - na Central: cliente `ecommerceAdmin`, tela e ligação com contrato e Asaas (repositório
    `central-sysordem`);
  - no servidor: gerar `API_CENTRAL_ADMIN_SECRET` (e o mesmo na Central) e reinstalar o site do
    nginx com a linha `/api/central/` (a API já recusa sem ela).

