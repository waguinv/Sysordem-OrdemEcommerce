# 16 — Roadmap sugerido

Os prazos são estimativas para equipe pequena e devem ser recalibrados após discovery técnico. Priorizar entregas demonstráveis.

## Sprint 0 — Discovery e fundação
- Validar stack, repositório e convenções.
- Definir arquitetura e ADRs.
- Pipeline CI e Docker local.
- Modelo tenant, usuário, papéis e RLS.
- Design system e navegação.

## Fase 1 — MVP operacional
- Onboarding e empresa.
- Produtos, clientes, fornecedores.
- Estoque ledger e inventário básico.
- Tabelas de preço atacado/varejo.
- Pedidos e vendas.
- Financeiro básico.
- Dashboard essencial.
- Testes de isolamento e auditoria.

## Fase 2 — PDV e compras
- Caixa e sessões.
- Scanner de código de barras.
- Compras e recebimento.
- Pagamentos e estornos.
- Testes de concorrência de estoque.

## Fase 3 — Loja virtual e expedição
- Storefront comum a todos os planos.
- Carrinho, checkout e PSP.
- Pedidos unificados.
- Separação, embalagem e retirada/entrega.
- Portal de assinatura e entitlements.

## Fase 4 — Fiscal e produção comercial
- Selecionar provedor fiscal.
- Configurar perfis e cadastros.
- Homologação NF-e/NFC-e conforme elegibilidade.
- XML, rejeições e eventos.
- Auditoria fiscal, exportação contábil.
- Revisão profissional e lançamento piloto.

## Fase 5 — Marketplace
- Framework e conectores.
- Escolher primeiro canal por pesquisa de clientes.
- Sandbox, autorização, catálogo, estoque e pedidos.
- Conciliação conforme API.

## Fase 6 — Inteligência e escala
- BI avançado.
- Assistente de consulta somente leitura.
- Previsões e recomendações.
- Automação com aprovação.
- Otimização de custos e escala.

## Critério de avanço
Não iniciar fase seguinte com falhas críticas de segurança, dados, estoque, pagamentos ou fiscal na fase anterior.
