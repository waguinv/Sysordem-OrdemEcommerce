# Decisões, nomes e plano (data-base 31/01/2027)

> Data: 11/12/2026 · Fonte: respostas do responsável pelo produto às perguntas Q1–Q9 de [`ANALISE_E_MELHORIAS.md`](ANALISE_E_MELHORIAS.md).
> Itens marcados **[verificar]** dependem de checagem externa (contrato, documentação oficial, jurídico) antes de codificar.

---

## 1. Nome do produto

**Empresa:** SysOrdem Soluções Digitais. **Produto:** ✅ **Ordem+ E-commerce** — escolhido pelo responsável em 11/12/2026 (opção 8 abaixo). Mantém a marca da empresa no nome do produto.

A lista abaixo fica como histórico das opções avaliadas.

| # | Nome | Ideia | Por que funciona |
|---|---|---|---|
| ⭐ 1 | **Vendaí** | "venda" + "aí" | Brasileiro, fala como o feirante fala, lembra ação ("vendaí!"). Funciona como app no celular |
| ⭐ 2 | **Ordo** | "ordem" em latim | Liga direto à SysOrdem; curto, internacional, soa como tecnologia ("Ordo, por SysOrdem") |
| 3 | **Lojou** | "loja" + "jou" | Verbo inventado: "já lojou hoje?". Bom para a loja virtual |
| 4 | **Kaixa** | caixa / PDV | Lembra caixa e dinheiro; o K dá ar tech |
| 5 | **Pedix** | pedido + x | Foco em pedidos de todos os canais |
| 6 | **Fluxo** | fluxo de venda, estoque e dinheiro | Simples, palavra conhecida, fácil de falar ao telefone |
| 7 | **Bancah** | banca de feira | Nasce do público de feira; menos adequado para loja grande |
| ✅ 8 | **Ordem+** | Ordem + mais recursos | Mantém a marca da empresa; menos memorável — **escolhido** |

**Recomendação original:** Vendaí ou Ordo. **Decisão:** Ordem+ E-commerce.

> **[verificar] — pendente para Ordem+ E-commerce:** disponibilidade ainda não checada. Antes de registrar domínio ou criar logo: busca de marca no **INPI** (classes 9, 35 e 42), domínios `.com.br`/`.com`, @ em Instagram/TikTok e nome nas lojas de apps. Nomes curtos costumam já estar registrados.

---

## 2. Decisões registradas (ADRs novos)

### ADR-0006 — Frontend único em TypeScript com renderização no servidor
**Decisão (Q2: "sim, o mais eficiente").** Com **um desenvolvedor**, o mais eficiente é **um único app frontend** (framework React com SSR, ex.: Next.js — versão fixada no Sprint 0) que serve:
- `/{loja}` → **storefront** público, renderizado no servidor, cacheável, SEO e prévia de link no WhatsApp;
- `/app` → **painel/PDV/expedição** como PWA instalável no celular.

Backend continua **FastAPI + PostgreSQL + Redis** (decisão original mantida). Um repositório, um design system, um deploy de frontend.

### ADR-0007 — n8n self-hosted na VPS, em modo fila
**Decisão (Q3).** n8n roda na mesma VPS via Docker Compose, em *queue mode* (Redis como broker, worker separado), **atrás do proxy TLS e sem porta pública além do webhook**. Banco próprio do n8n (schema/DB separado do sistema). Regras do relatório mantidas: n8n só reage a eventos assinados (HMAC + timestamp) e chama a API com token de serviço por tenant; nunca decide dinheiro/estoque/fiscal.
- Capacidade da VPS: começar com uma instância; se a carga crescer, mover n8n para VPS própria sem mudar contrato.
- **[verificar]** licença atual do n8n para uso dentro de SaaS comercial (uso interno vs. expor editor a clientes). O plano atual **não expõe o editor** a clientes.

### ADR-0008 — IA: menor custo com qualidade (roteamento por tarefa)
**Decisão (Q4: "melhor prática e menor custo").** Provedor: **Anthropic Claude**, atrás de um adaptador `AIProvider` (troca futura sem reescrever módulos). Preços de tabela da API (por milhão de tokens, entrada/saída):

| Tarefa | Modelo | Preço (US$/MTok) | Técnica de custo |
|---|---|---|---|
| Cadastro por foto/voz, classificação, extração de planilha | **Claude Haiku 5.5** (`claude-haiku-5-5`) | 0,10 / 0,50 | Saída estruturada (JSON validado), prompt fixo com *cache* |
| Resumo diário, relatórios noturnos | **Claude Haiku 5.5** via **Message Batches** | 50% do preço normal | Processa todos os tenants de madrugada em lote |
| "Pergunte ao seu negócio" (chat com ferramentas de leitura) | **Claude Haiku 5.5** por padrão; escala para **Claude Sonnet 5.5** (`claude-sonnet-5-5`, 2,00 / 10,00) só quando a pergunta exigir várias consultas | — | *Prompt caching* das definições de ferramentas; esforço `low` em perguntas simples |

Guardrails: créditos de IA por tenant com teto rígido no backend; log de custo por chamada; nenhum dado pessoal de cliente final enviado sem necessidade (LGPD); IA nunca define dado fiscal nem altera saldo/preço.

### ADR-0009 — Pagamentos por adaptador (PSP-agnóstico)
**Decisão (Q5: "integrar as melhores do mercado").** Interface única `PaymentProvider`:
`create_pix_charge` · `create_card_checkout` (redirect/token do provedor, cartão nunca passa pelo servidor) · `create_boleto` · `refund` · `parse_webhook` (assinatura + deduplicação) · `split_rules` (se o provedor suportar).
- **Ordem de implementação sugerida:** 1º **Mercado Pago** (Pix, cartão, boleto e também maquininha Point — um contrato cobre loja e PDV); 2º **Asaas** (API documentada com Pix e split); depois Pagar.me/Efí/Stripe conforme demanda.
- Lojista cola suas credenciais no painel; ficam cifradas (`IntegrationCredentialReference`).
- **[verificar]** taxas, split e prazos de cada provedor na documentação e tabela oficiais — as comparações encontradas em blogs não são confiáveis o bastante para decidir.

### ADR-0010 — Maquininha: registro manual agora, integração por adaptador depois
**Decisão (Q9).** No MVP, a venda no PDV registra a forma de pagamento escolhida pelo operador (Pix, dinheiro, débito, crédito na maquininha) e o **NSU/autorização é opcional**. Interface `PosTerminalProvider` preparada:
`send_charge_to_terminal` · `get_status` · `cancel` · `parse_webhook`.
- 1º conector: **Mercado Pago Point** — a documentação oficial descreve envio da cobrança do PDV para a maquininha e retorno de status por webhook; o Mercado Pago anuncia uma **API nova (Orders)** que substitui a anterior, então integrar direto nela. **[verificar]**
- Depois: Cielo (Conecta/LIO), Stone, PagBank — **[verificar]** cada portal de desenvolvedor; não encontrei documentação técnica pública suficiente de Stone e PagBank para estimar.

### ADR-0011 — WhatsApp em dois modos, configurável por loja
**Decisão (Q6: "as duas, prontas para configurar").** Interface `MessagingProvider` com dois adaptadores:
1. **Link `wa.me`** (padrão, gratuito): botões "Combinar pelo WhatsApp" geram mensagem pronta com o pedido; avisos ao lojista abrem a conversa.
2. **API oficial do WhatsApp Business** (opcional): mensagens automáticas via n8n usando *templates* aprovados. Requer conta Business verificada; custo por conversa. **[verificar]** regras e preços vigentes da Meta/provedor antes de ativar.

A loja escolhe o modo em *Configurações → WhatsApp*. Sem API configurada, tudo funciona por link.

### ADR-0012 — Catálogo genérico com vestuário como primeiro segmento
**Decisão (Q7).** Variações **P0** no modelo genérico:
- `Product` → `ProductVariant` com **atributos configuráveis** (`AttributeDefinition`: Tamanho, Cor, Voltagem, Sabor, Numeração…).
- **"Modelos de segmento"** (templates) pré-configuram atributos, grade e categorias: *Vestuário* (P/M/G/GG, 34–48, cores) vem pronto; *Calçados*, *Alimentos*, *Eletrônicos* entram depois sem mudar código.
- Estoque, preço e código de barras são **por variante**. Peça sem EAN recebe **código interno** (ver etiquetas em `19_EXPEDICAO_SPEC.md`).

### ADR-0013 — Expedição mobile com conferência por leitura
Ver [`docs/especificacoes/19_EXPEDICAO_SPEC.md`](../especificacoes/19_EXPEDICAO_SPEC.md).

### ADR-0014 — Identidade visual por empresa
Logo, cores, ícone e fonte por empresa viram tokens usados na loja, app instalado, pedido, recibo, etiquetas, mensagens e (opcional) no painel, com contraste automático. Ver [`docs/especificacoes/20_IDENTIDADE_VISUAL_SPEC.md`](../especificacoes/20_IDENTIDADE_VISUAL_SPEC.md).

---

## 3. Plano: 1 pessoa + 2 contas do Claude Code, data-base 31/01/2027

> Atualizado em 11/12/2026: **31/01/2027 é data-base** (meta, não prazo rígido). O responsável trabalha sem horário fixo e usará **duas contas do Claude Code em paralelo**.

**O que muda com duas contas:** dobra a capacidade de *escrever e testar* código, mas **não** a de decidir, revisar e homologar — isso continua sendo você. Também não acelera o que depende de terceiros (homologação de PSP, contador, aprovação de templates do WhatsApp). Por isso o fiscal continua fora da data-base: a limitação é externa, não de capacidade.

### 3.1 Como trabalhar com duas contas sem uma estragar o trabalho da outra
**Pré-requisito (Sprint 0, dia 1):** esta pasta ainda **não é um repositório git**. Criar repositório git + GitHub privado, proteção da branch `main` (só entra por pull request com CI verde) e CI rodando lint, tipos, testes e teste de isolamento entre empresas.

| Regra | Por quê |
|---|---|
| **Cada conta trabalha em uma "faixa" com pastas próprias** (tabela abaixo) | Duas sessões editando o mesmo arquivo = conflito e trabalho perdido |
| **Cada tarefa em sua própria branch/worktree** (`feat/A-…`, `feat/B-…`) | Isola as mudanças até o merge |
| **Contrato de API primeiro**: a Conta A publica o OpenAPI do endpoint *antes* de implementar; a Conta B gera o cliente TypeScript e trabalha contra um mock | As duas faixas avançam ao mesmo tempo sem esperar uma pela outra |
| **Revisão cruzada**: o PR da Conta A é revisado por uma sessão da Conta B (e vice-versa) antes de você aprovar o merge | Substitui o "segundo desenvolvedor" que você não tem |
| **Arquivos compartilhados** (`CLAUDE.md`, contrato OpenAPI, `docker-compose`, CI) só mudam em PR próprio, um de cada vez | São os pontos de colisão mais comuns |
| **Migrações de banco só na Conta A**, numeradas em sequência | Duas migrações paralelas quebram a ordem do Alembic |
| **Tarefas pequenas** (meio dia a 2 dias) com critério de aceite escrito no backlog, coluna "Conta" | Contexto curto = menos erro do agente; fácil de revisar |
| `main` atualizada na sua faixa ao começar cada tarefa | Evita divergência longa |

> Confirme nos termos do seu plano da Anthropic que o uso de duas contas pela mesma pessoa é permitido no seu caso — **não verifiquei isso**.

### 3.2 Faixas
| | **Conta A — Núcleo (backend)** | **Conta B — Experiência (frontend)** |
|---|---|---|
| Pastas | `apps/api`, `migrations`, `apps/worker`, `infra/n8n` (fluxos), testes de backend | `apps/web` (loja, painel, PDV, expedição PWA), `packages/ui` (design system + tokens de marca), testes E2E |
| Responsável por | Tenant/RLS, auth, catálogo/grade, estoque ledger, pedidos, pagamentos (adaptadores), expedição (regras), eventos/outbox, n8n | Telas, acessibilidade, marca por empresa, leitura de código pela câmera, etiquetas (layout/impressão), modo fácil |

### 3.3 Cronograma (data-base)
| Semana | Conta A — Núcleo | Conta B — Experiência | Pronto quando |
|---|---|---|---|
| 1 (14–20/12) | Repositório, Docker, CI; auth; tenant + **RLS** + teste entre empresas | Design system com **tokens de marca** (ADR-0014), layout do painel, login | Tenant A não lê tenant B em teste; tela de login com marca |
| 2 (21–27/12) | Produtos com **grade** (ADR-0012), código interno, estoque **ledger** + reserva | Cadastro de produto/grade no celular, **painel de marca** (logo, cores, contraste) | Camiseta P/M/G/cores cadastrada pelo celular |
| 3 (28/12–03/01) | Pedidos + estados; API pública da loja (catálogo, sacola, preço atacado) | **Loja SSR** (catálogo, busca, sacola, modo fácil) com marca da empresa | Pedido da loja reserva estoque; preço recalculado no backend |
| 4 (04–10/01) | **Pix/cartão** via 1º PSP (sandbox) + webhook idempotente; WhatsApp `wa.me` | Checkout, página do pedido, PWA da loja (manifest por empresa) | Reenvio de webhook não duplica pagamento |
| 5 (11–17/01) | Expedição: tarefas automáticas, divergências, romaneio, eventos | Telas de separação/conferência/despacho, **leitura por câmera**, etiquetas | Item errado é bloqueado; etiqueta imprime |
| 6 (18–24/01) | PDV (maquininha separada), 3 automações n8n, cadastro por foto (IA), **Melhor Envio (sandbox)** | PDV no celular, dashboard essencial, recibo com marca | Venda no balcão baixa estoque; resumo do dia chega |
| 7 (25–31/01) | Segurança, backup testado, observabilidade | Acessibilidade (WCAG AA), testes E2E dos fluxos críticos, termos/privacidade | Checklist de release do `11_SECURITY_LGPD`; piloto com 1–3 lojistas |

**Entrou na data-base com as duas contas:** marca por empresa, PWA por loja e etiqueta Melhor Envio em sandbox (antes ficavam para depois).

### 3.4 Continua depois de 31/01 (e por quê)
- **Fiscal (NF-e/NFC-e):** depende de provedor homologado e revisão de contador — limitação externa. MVP vende com **recibo não fiscal**.
- Marketplaces, multi-filial, API pública para clientes, SSO, compras completas, financeiro avançado, IA estágios 2–3, Correios por contrato, integração com maquininha.

### 3.5 Riscos
1. **Você é o gargalo de revisão**: com duas contas produzindo, a fila de PRs cresce. Mitigar com tarefas pequenas, revisão cruzada entre contas e CI rígida — nunca aprovar PR com teste falhando.
2. **Divergência entre faixas**: mitigar com contrato OpenAPI primeiro e merge frequente.
3. Homologação do PSP fora do seu controle → abrir conta na **semana 1**.
4. Feriados de 24–25/12 e 31/12–01/01 (para terceiros, não para você).

---

## 4. Ações externas que só você pode fazer (começar já)
- [ ] Busca de marca no INPI e registro de domínio do nome escolhido.
- [ ] Conta de desenvolvedor no **Mercado Pago** (credenciais de teste) e, depois, Asaas.
- [ ] Conta no **Melhor Envio** (sandbox) para etiquetas.
- [ ] Conta na **Anthropic** (API) com limite de gasto configurado.
- [ ] Se quiser API do WhatsApp: conta Meta Business verificada.
- [ ] Conversar com um contador sobre o escopo fiscal pós-MVP.
- [ ] Ler a licença atual do n8n.
