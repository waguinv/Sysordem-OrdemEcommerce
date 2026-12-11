# Análise técnica e melhorias sugeridas

> Data da análise: 11/12/2026 · Base analisada: `README.md` + `Projeto_SaaS_Gestao_Comercial_Claude_Code.zip` (33 arquivos de especificação).
> Protótipos visuais desta proposta: [`prototipo/dashboard.html`](../../prototipo/dashboard.html) e [`prototipo/loja.html`](../../prototipo/loja.html). **Todos os números dos protótipos são fictícios.**

---

## 1. Diagnóstico: onde o projeto está

**Ainda não existe código.** O projeto é uma especificação: 18 documentos, 5 ADRs, backlog e papéis de agentes. Essa especificação é **boa e madura** em fundação técnica:

| Ponto forte | Por que importa |
|---|---|
| Multi-tenant com RLS no PostgreSQL + teste negativo entre empresas | Evita o pior incidente possível em SaaS: um cliente ver dados de outro |
| Estoque como *ledger* imutável + reservas + idempotência | Necessário quando loja, PDV, WhatsApp e marketplace vendem o mesmo item |
| *Transactional outbox* para eventos | É exatamente o ponto de encaixe certo para automações (n8n) e IA |
| Fiscal e marketplace por adaptadores | Troca de provedor sem reescrever o núcleo |
| Uma única loja para todos os planos (ADR-0002) | Manutenção única; o plano só libera recursos |
| Preço sempre recalculado no backend | Impede fraude no checkout |

O que falta não é rigor técnico, e sim **produto, experiência e automação**. A especificação foi escrita do ponto de vista do *sistema*, não do *lojista*. Abaixo estão as lacunas.

---

## 2. Lacunas encontradas (com referência ao documento)

### 2.1 Lacunas de produto para o público que você descreveu
Você quer atender **do MEI de feira à loja grande**. A especificação atual cobre bem a pequena empresa "de escritório", mas deixa pontas soltas nos dois extremos:

| # | Lacuna | Onde está no doc | Impacto |
|---|---|---|---|
| G1 | **Variações (tamanho × cor) são P1**, não P0 | `02_PRD` §2: "P1: kits/composição e produtos com variações" | Para **roupas**, grade é obrigatória desde o dia 1. Sem ela o MEI de feira não consegue cadastrar uma camiseta P/M/G |
| G2 | **Pix não é citado explicitamente** | `08_ECOMMERCE` fala só em "PSP" | No Brasil, Pix é o meio dominante no pequeno varejo; precisa ser o caminho padrão |
| G3 | **WhatsApp aparece só como "complemento"** | `13_SUBSCRIPTIONS` §Complementos | O MEI de feira vende pelo WhatsApp. "Pedido pelo WhatsApp" deveria ser um canal de venda nativo da loja |
| G4 | **PDV offline é P1** e o PDV inteiro é Fase 2 | `02_PRD` §4, `16_ROADMAP` | Feira não tem internet estável. Para esse público, o PDV no celular *é* o produto |
| G5 | **Onboarding sem perfil por segmento** | `02_PRD` §1 "onboarding guiado" | Feirante e atacadista não podem ver os mesmos 14 menus. Precisa de "modo" por tipo de negócio |
| G6 | **Multi-filial e depósitos são P1; não há SSO nem API pública para cliente** | `02_PRD` §1, `06_API` | Lojas grandes pedem filiais, integração com ERP próprio, webhooks de saída e login corporativo |
| G7 | **Storefront como React SPA** | `03_ARCHITECTURE` §2 | Loja virtual precisa de SEO e carregamento rápido no 4G. SPA puro prejudica as duas coisas |
| G8 | **Nenhuma camada de automação definida** | `03_ARCHITECTURE` §6 define eventos, mas ninguém os consome além do core | É aqui que entra o n8n (seção 4) |
| G9 | **IA está toda na Fase 6** | `16_ROADMAP` | Há usos de IA de baixo risco que ajudam *agora* (cadastro de produto por foto), sem tocar em dinheiro/fiscal |
| G10 | ✅ **Nome definido: Ordem+ E-commerce** (11/12/2026). Identidade visual por empresa no ADR-0014 | `README` | Protótipos ainda usam "SysOrdem" como provisório (ajuste da faixa B) |

### 2.2 Riscos de escopo
- **Escopo muito grande para equipe pequena**: ERP + PDV + loja + fiscal + marketplace + expedição + SaaS + IA. O roadmap só entrega loja na Fase 3. **Sugestão:** um MVP vertical "vender hoje" (seção 6), que já gera receita e valida o produto.
- **Fiscal** continua sendo o maior risco jurídico. A abordagem do doc (provedor homologado + validação de contador) está correta; não mudar.

---

## 3. Arquitetura proposta (evolução, não ruptura)

Mantém **tudo** que os ADRs decidiram (monólito modular FastAPI, PostgreSQL+RLS, Redis, outbox) e adiciona três peças. Cada uma exige um ADR novo, conforme o `CLAUDE.md`.

```
                         ┌──────────────────────────────┐
  Cliente final  ─────►  │  Storefront (SSR, edge cache) │──┐
  (celular 4G)           └──────────────────────────────┘  │
                         ┌──────────────────────────────┐  │   ┌───────────────────────────┐
  Lojista / PDV  ─────►  │  App ERP/PDV (PWA, offline)   │──┼──►│ API FastAPI (monólito     │
                         └──────────────────────────────┘  │   │ modular) — autoridade de  │
                                                           │   │ preço, estoque, permissão │
  WhatsApp, Pix, ────── webhooks assinados ────────────────┘   └──────────┬────────────────┘
  marketplaces                                                           │ outbox (após commit)
                                                                          ▼
                    ┌──────────────────────┐     eventos assinados   ┌───────────────┐
                    │  Camada de IA        │◄────────────────────────│ Redis / fila  │
                    │  (tools com escopo   │                         └──────┬────────┘
                    │   de tenant, logs,   │                                │
                    │   créditos)          │◄──── chama tools ────┐         ▼
                    └──────────────────────┘                      │  ┌──────────────────┐
                                                                  └──│ n8n (queue mode) │
                                                                     │ automações de    │
                                                                     │ comunicação/rotina│
                                                                     └──────────────────┘
```

### ADR-0006 (proposto): Storefront com renderização no servidor
- Separar `apps/storefront` com SSR/SSG (ex.: Next.js ou framework equivalente — **versão a definir no Sprint 0**, como o próprio `PROMPT_INICIAL` exige).
- Página de produto pré-renderizada e cacheada por loja; preço/estoque buscados no momento da compra (o backend continua sendo autoridade).
- Ganho: SEO real, abertura rápida em celular barato, link compartilhável no WhatsApp com prévia (Open Graph).

### ADR-0007 (proposto): n8n como orquestrador de automações *periféricas*
Ver seção 4.

### ADR-0008 (proposto): Camada de IA com ferramentas (tools) escopadas por tenant
Ver seção 5.

### Outras modernizações recomendadas
| Área | Sugestão | Motivo |
|---|---|---|
| Contrato API | Gerar o cliente TypeScript a partir do OpenAPI do FastAPI | Frontend nunca diverge do backend |
| Busca da loja | Busca tolerante a erro de digitação + busca semântica (extensão `pgvector` no próprio PostgreSQL) | "camiseta azul m" encontra "Camiseta Básica Azul — M"; não precisa de outro banco |
| Observabilidade | OpenTelemetry (já citado no doc) + rastreio de erros no frontend | Achar o erro antes do cliente ligar |
| Multi-filial | Antecipar `Branch`/`Warehouse` no modelo desde a Fase 1 (mesmo com UI em P1) | Migrar isso depois é caro |
| API pública + webhooks de saída | Para o plano de loja grande | Grandes clientes querem integrar com o que já têm |

---

## 4. Automação com n8n — onde usar e onde **não** usar

### 4.1 Regra de ouro
**n8n nunca decide dinheiro, estoque ou fiscal.** Ele reage a eventos que o núcleo já confirmou e executa tarefas de comunicação e rotina. Assim, uma falha no n8n nunca corrompe dado de negócio.

```
Núcleo (FastAPI) confirma pedido ──► outbox ──► webhook assinado (HMAC + timestamp) ──► n8n
n8n precisa de dado/ação ──► chama a API pública com token de serviço escopado por tenant
```

### 4.2 Fluxos sugeridos (todos acionados por eventos já previstos no `03_ARCHITECTURE` §6)

| Evento | Automação n8n | Público |
|---|---|---|
| `OrderCreated` (canal loja) | Mensagem no WhatsApp para o lojista: "Novo pedido #123 — R$ 89,90 — Pix aguardando" | Todos |
| `PaymentRecorded` | Confirmação ao cliente final + aviso de separação | Todos |
| `StockMovementCreated` abaixo do mínimo | Alerta de reposição + rascunho de pedido de compra para aprovação | Essencial+ |
| Carrinho abandonado (com consentimento — exigido em `02_PRD` §7) | Lembrete único após X horas | Profissional+ |
| Agendado diário 20h | "Resumo do dia" por WhatsApp/e-mail gerado pela IA (seção 5) | Todos |
| `FiscalDocumentRejected` | Alerta com a rejeição em linguagem simples + link para corrigir | Planos com fiscal |
| `ShipmentDispatched` | Código de rastreio ao cliente | Profissional+ |
| `SubscriptionChanged` / inadimplência | Régua de cobrança da própria SaaS | Interno |

### 4.3 Como rodar com segurança
- **Modo fila (queue mode)**: a documentação oficial do n8n descreve rodar com `EXECUTIONS_MODE=queue`, Redis como broker e workers separados; o processo principal recebe o webhook e um worker executa. Você já terá Redis — reaproveita.
- **Aprovação humana**: o nó *AI Agent* do n8n suporta *human review* em ferramentas sensíveis (a execução pausa até alguém aprovar ou negar). Usar isso em qualquer ação da IA que envie mensagem ou altere registro.
- **Multi-tenant**: um único n8n atende todos os tenants; cada execução carrega o `tenant_id` vindo do evento **assinado**, nunca de entrada externa. Credenciais de WhatsApp por tenant ficam no núcleo (cifradas, `IntegrationCredentialReference`), e o n8n pede o envio via API — não guarda token de cliente.
- **Templates por tenant**: o lojista liga/desliga automações num painel "Automações" do próprio SysOrdem (o lojista **não** entra no editor do n8n).

> ⚠️ **Licença — verificar antes de decidir.** O n8n é distribuído sob licença *fair-code*, não open source tradicional. Usá-lo internamente para automatizar sua SaaS é diferente de expor o editor do n8n para seus clientes. Leia a licença vigente (e, se for o caso, consulte o plano comercial/embed do n8n) antes do ADR-0007. **Não estou afirmando qual uso é permitido** — isso precisa de leitura da licença atual e, idealmente, de um advogado.

---

## 5. Inteligência artificial — por estágio de risco

O doc (`07_MODULE_SPECIFICATIONS` §IA) exige: somente leitura no início, autorização por tenant, controle de custo, logs e explicação de fonte. A proposta abaixo respeita isso e antecipa apenas o que é de **baixo risco**.

### Estágio 1 — já no MVP (não toca em dinheiro, estoque ou fiscal)
| Recurso | Como funciona | Para quem ajuda |
|---|---|---|
| **Cadastro por foto** | Lojista tira foto da peça → IA sugere título, descrição, categoria, cor e atributos. **Lojista revisa e confirma** | Feirante que não sabe escrever descrição |
| **Cadastro por voz** | "Camiseta preta, tamanhos P M G, 39,90" → formulário preenchido | Quem tem dificuldade de digitar |
| **Importação inteligente de planilha** | Lê CSV/planilha bagunçada, mapeia colunas, mostra prévia (o doc já pede prévia + relatório de erros) | Loja grande migrando de outro sistema |
| **Busca semântica na loja** | Embeddings dos produtos em `pgvector` | Cliente final |

### Estágio 2 — consulta (somente leitura)
| Recurso | Como funciona |
|---|---|
| **"Pergunte ao seu negócio"** | Chat no dashboard: "quanto vendi de calça no sábado?" A IA usa *tools* que chamam endpoints de leitura já escopados por tenant e RBAC. Toda resposta mostra **de onde veio o número** (link para o relatório) |
| **Resumo diário** | Gerado à noite e enviado pelo n8n |
| **Alertas de anomalia** | "Vendas de terça caíram 40% vs. média de 4 terças" — cálculo estatístico no backend; a IA só redige a explicação |
| **Previsão de reposição** | Baseada no ledger de estoque; sugestão, nunca compra automática |

### Estágio 3 — ações com aprovação
- Rascunho de pedido de compra, sugestão de preço/promoção, resposta automática a clientes na loja (estoque, tamanho, prazo). Toda ação passa por **aprovação humana** e auditoria (`AuditLog`).

### Fora do alcance da IA (sempre)
- Definir NCM, CFOP, CST/CSOSN ou alíquotas. No máximo "sugerir para o contador revisar", com aviso visível — alinhado a `10_FISCAL_SPEC`.
- Conceder desconto, alterar saldo, estornar, cancelar nota.

### Guardrails técnicos
- **Créditos de IA por tenant** (já previsto em `13_SUBSCRIPTIONS` §Complementos) com limite rígido no backend.
- Não enviar dado pessoal do cliente final ao modelo quando não for necessário (LGPD, `11_SECURITY_LGPD`); avaliar transferência internacional conforme o provedor escolhido.
- Registrar prompt, ferramentas chamadas e custo por execução (sem dados sensíveis).
- Provedor de modelo atrás de um adaptador (mesmo padrão do fiscal) — **escolha do provedor está em aberto (pergunta Q4)**.

---

## 6. Experiência do usuário: do feirante à loja grande

### 6.1 Um produto, três "jeitos de usar" (sem fork — respeita ADR-0002)
No onboarding, **uma pergunta**: *"Como você vende hoje?"*

| Perfil | O que aparece primeiro | Menus visíveis no início |
|---|---|---|
| 🧺 **Feira / rua / WhatsApp** | Botão gigante "Vender", "Cadastrar produto por foto", link da loja para compartilhar | Vender · Produtos · Minha loja · Dinheiro |
| 🏪 **Loja física + online** | PDV, estoque, pedidos da loja | + Pedidos · Estoque · Clientes · Relatórios |
| 🏢 **Atacado / rede / várias lojas** | Tabelas de preço, filiais, expedição, integrações | Todos os 14 menus do `12_UX_UI` |

É **o mesmo código**; muda só a configuração inicial de menus e atalhos (e o usuário pode trocar quando quiser). Isso é compatível com "mostrar apenas menus permitidos e relevantes" (`12_UX_UI`).

### 6.2 Loja virtual (ver protótipo `loja.html`)
Decisões aplicadas no protótipo:
- **"Modo fácil"** (letras maiores, botões maiores, menos informação por tela) — botão visível no topo, lembra a escolha.
- **Preço de atacado explícito**: "R$ 39,90 · a partir de 6 un. R$ 32,90" e barra de progresso "faltam 2 peças para o preço de atacado".
- **Grade de tamanho/cor clicável**, tamanhos esgotados riscados (não escondidos).
- **Três formas de finalizar**, todas criando pedido no núcleo: Pix (padrão), cartão via PSP, **"Combinar pelo WhatsApp"**.
- **Busca por voz** opcional (usa a API de voz do navegador quando disponível).
- **Carrinho fixo no rodapé** no celular, total sempre visível, frete informado antes do fim (exigência do `08_ECOMMERCE` §UX).
- Contraste alto, foco visível, alvos de toque ≥ 44 px (meta WCAG 2.2 AA do doc).

### 6.3 Dashboard (ver protótipo `dashboard.html`)
- Indicadores com **definição no tooltip** ("Receita líquida gerencial = faturamento − descontos − cancelamentos; não é lucro contábil") — exigido em `07_MODULE` §Dashboard e `12_UX_UI`.
- Vendas por canal (Loja, PDV, WhatsApp, Marketplace) — o doc pede "vendas por canal".
- Mapa de calor dia × hora: mostra ao feirante *quando* ele vende mais.
- Estoque crítico com status por ícone + texto (não só cor).
- Funil de pedidos por status (os estados do `04_DOMAIN_MODEL`).
- Painel "Pergunte ao seu negócio" (IA estágio 2) e feed de automações n8n.
- Tema claro/escuro, gráficos com tooltip e alternativa em tabela.

---

## 7. Roadmap ajustado (sugestão)

| Fase | Original | Proposta |
|---|---|---|
| Sprint 0 | Fundação | **Igual** + design system com tokens claro/escuro + ADRs 0006–0008 |
| **Fase 1** | ERP operacional | **"Vender hoje"**: empresa, produtos **com grade**, estoque ledger, loja SSR básica, Pix via PSP, pedido pelo WhatsApp, dashboard essencial, cadastro por foto (IA estágio 1), 3 automações n8n (novo pedido, pagamento, estoque baixo) |
| Fase 2 | PDV e compras | PDV **mobile offline-first** + caixa + compras + atacado completo |
| Fase 3 | Loja e expedição | Cupons, domínio próprio, carrinho abandonado, expedição, assinatura/entitlements |
| Fase 4 | Fiscal | **Igual** (com contador e provedor homologado) |
| Fase 5 | Marketplace | **Igual** |
| Fase 6 | IA e escala | IA estágios 2 e 3, multi-filial completo, API pública, SSO |

---

## 8. Perguntas em aberto — ✅ respondidas em 11/12/2026

> Respostas, ADRs 0006–0013, nomes sugeridos e plano até 31/01/2027: [`DECISOES_E_PLANO.md`](DECISOES_E_PLANO.md). Expedição: [`../especificacoes/19_EXPEDICAO_SPEC.md`](../especificacoes/19_EXPEDICAO_SPEC.md).

**Q1. Nome:** "SysOrdem" é o nome comercial ou só o nome da pasta? → SysOrdem é a empresa; o produto é **Ordem+ E-commerce**.
**Q2. Stack do storefront:** aceita separar a loja em um framework com renderização no servidor (ADR-0006), mantendo FastAPI no backend?
**Q3. n8n:** self-hosted na mesma VPS (o doc prevê VPS + Docker) ou n8n Cloud? Já leu a licença para o seu caso de uso?
**Q4. IA:** tem preferência de provedor de modelo (ou restrição de custo/LGPD)?
**Q5. PSP:** já escolheu o provedor de pagamento (Pix, cartão, boleto)? Precisa de split de pagamento?
**Q6. WhatsApp:** pretende usar a API oficial do WhatsApp Business (via provedor) ou só links `wa.me` no início? (A segunda é grátis e simples; a primeira permite mensagens automáticas, mas tem custo e regras de template.)
**Q7. Segmento-alvo inicial:** começamos validando com **vestuário**? Isso decide se grade (tamanho × cor) vira P0.
**Q8. Equipe e prazo:** quantas pessoas vão desenvolver e qual a data-alvo do primeiro cliente pagante?
**Q9. Maquininha no PDV:** o feirante usará maquininha própria separada (registro manual da forma de pagamento) ou quer integração com algum adquirente?
