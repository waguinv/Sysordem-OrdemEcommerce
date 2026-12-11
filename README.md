# Ordem+ E-commerce · Gestão comercial e loja virtual (SaaS)

> **Ordem+ E-commerce** é um produto da **SysOrdem Soluções Digitais** (decisão de nome em [`docs/analise/DECISOES_E_PLANO.md`](docs/analise/DECISOES_E_PLANO.md) §1).

Plataforma SaaS multiempresa para MEIs, microempresas e pequenas empresas que vendem no varejo e/ou atacado — da banca de feira à loja com várias unidades. Reúne loja virtual, PDV, estoque, pedidos, expedição pelo celular, financeiro, dashboards, automações (n8n) e IA, com a **marca de cada cliente**.

**Princípio obrigatório:** uma única plataforma e um único motor de loja virtual para todos os planos. Os planos liberam recursos, limites e franquias; não criam versões inferiores.

## Situação
🟡 **Sprint 0 em andamento.** Base da API, Docker Compose e CI (FND-001). Próximos: autenticação (FND-002) e isolamento entre empresas com RLS (TEN-001).
Data-base do MVP: **31/01/2027** (meta).

## Onde está cada coisa
| Caminho | Conteúdo |
|---|---|
| [`CLAUDE.md`](CLAUDE.md) | Instruções permanentes para o Claude Code, incluindo as regras das **duas faixas de trabalho** |
| [`docs/analise/DECISOES_E_PLANO.md`](docs/analise/DECISOES_E_PLANO.md) | Decisões vigentes (ADRs 0006–0014), nomes, plano e cronograma |
| [`docs/analise/ANALISE_E_MELHORIAS.md`](docs/analise/ANALISE_E_MELHORIAS.md) | Análise técnica da especificação original e melhorias |
| [`docs/especificacoes/`](docs/especificacoes) | Especificações 01–20 (produto, arquitetura, módulos, segurança, testes, expedição, identidade visual) |
| [`docs/decisoes/`](docs/decisoes) | ADRs |
| [`docs/BACKLOG.csv`](docs/BACKLOG.csv) | Backlog com prioridade, dependência e faixa (Conta A/B) |
| [`apps/api/`](apps/api) | API do núcleo (FastAPI) — como rodar no README da pasta |
| [`docker-compose.yml`](docker-compose.yml) | Ambiente local: API, Postgres, Redis e n8n (perfil `n8n`) |
| [`prototipo/`](prototipo) | Protótipos HTML: `dashboard.html`, `loja.html` (com 🎨 marca da loja), `expedicao.html` — dados fictícios |

## Como trabalhamos
- Uma branch por tarefa (`feat/A-…` núcleo/backend, `feat/B-…` experiência/frontend); nada vai direto para a `main`.
- Todo PR segue o modelo em `.github/pull_request_template.md`, passa na CI e recebe revisão cruzada antes do merge.
- Detalhes em [`CLAUDE.md`](CLAUDE.md) e [`docs/especificacoes/17_CLAUDE_CODE_WORKFLOW.md`](docs/especificacoes/17_CLAUDE_CODE_WORKFLOW.md).

## Avisos
- Os valores dos planos são hipóteses comerciais, não preços finais.
- A emissão e o tratamento fiscal dependem do regime, UF, município, operação e regras vigentes. Validar com contador e provedores fiscais.
- Integrações (pagamentos, maquininhas, transportadoras, WhatsApp, marketplaces) dependem de APIs oficiais, contratos e homologação de cada parceiro.
- Não armazenar dados de cartão. Usar PSP/gateway tokenizado.
- Antes de produção: revisão jurídica, fiscal, de segurança, privacidade e carga.
