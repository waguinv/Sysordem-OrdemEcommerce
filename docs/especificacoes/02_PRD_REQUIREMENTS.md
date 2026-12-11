# 02 — PRD e requisitos

Prioridade: P0 = indispensável para MVP seguro; P1 = importante para primeira versão comercial; P2 = evolução.

## 1. Cadastro e configuração
- P0: cadastro de empresa, dados fiscais básicos, endereço, fuso horário e preferências.
- P0: usuários, convite, recuperação de acesso e papéis.
- P0: onboarding guiado e checklist de configuração.
- P1: filiais, depósitos e caixas múltiplos.
- P1: importação assistida de produtos e clientes por CSV.

## 2. Produtos e estoque
- P0: produto, SKU, código de barras, unidade, categoria, custo, preço e situação.
- P0: saldo por depósito e movimentações imutáveis.
- P0: entradas, saídas, ajustes, reservas e inventário.
- P0: unidade de venda e conversão de embalagem com fator explícito.
- P0: impedir saldo negativo por padrão; exceção configurável e auditada.
- P1: lotes, validade e rastreabilidade.
- P1: múltiplos depósitos, transferência e estoque mínimo.
- P1: kits/composição e produtos com variações.
- P2: inventário por coletor/câmera e previsão de reposição.

## 3. Atacado e varejo
- P0: preço unitário e tabela de preços.
- P0: regras de preço por quantidade e cliente/grupo.
- P0: quantidade mínima/múltipla e conversão unidade-caixa-pacote.
- P0: desconto limitado por permissão e margem mínima configurável.
- P1: aprovação de desconto e pedido de atacado.
- P1: condição de pagamento por cliente.
- P2: cotação e negociação comercial.

## 4. Vendas, pedidos e PDV
- P0: orçamento, pedido, venda, itens, pagamentos e cancelamento controlado.
- P0: origem da venda (PDV, loja, marketplace, manual, API).
- P0: caixa, abertura, fechamento, sangria e suprimento.
- P0: leitor de código de barras como entrada de teclado; suporte a periféricos compatíveis.
- P0: recibo não fiscal e integração fiscal separada.
- P1: múltiplos operadores, turnos, devolução e troca.
- P1: operação offline limitada do PDV com fila local e reconciliação segura.
- P2: comissões e metas.

## 5. Financeiro
- P0: contas a pagar/receber, parcelas, categorias, centros de custo e fluxo de caixa.
- P0: lançamentos originados de vendas, compras e despesas.
- P0: baixa, estorno e trilha de auditoria.
- P1: recorrência, cobrança e inadimplência.
- P1: conciliação via arquivo/API bancária.
- P2: DRE gerencial e previsão de caixa.
- Não tratar relatório gerencial como escrituração ou apuração contábil oficial.

## 6. Compras e recebimento
- P0: fornecedor, cotação simples, pedido de compra e recebimento.
- P0: entrada no estoque e custo conforme política configurada.
- P1: importar XML por provedor fiscal, validar divergências e associar produtos.
- P1: devolução a fornecedor.
- P2: sugestão de compra por demanda e prazo de reposição.

## 7. E-commerce
- P0: loja virtual para todas as empresas e planos, mesma base de código e estrutura.
- P0: catálogo, categorias, busca, carrinho, checkout e pedidos.
- P0: preços e disponibilidade sincronizados com ERP.
- P0: identidade visual configurável dentro de opções padronizadas.
- P0: checkout seguro com PSP externo; não armazenar cartão.
- P1: domínio próprio, cupons, campanhas e SEO ampliado.
- P1: recuperação de carrinho com consentimento e regras de comunicação.
- P2: conteúdo/landing pages e integrações de marketing.

## 8. Expedição e entrega
- P0: fila de pedidos por status e separação.
- P1: conferência, embalagem, etiqueta e comprovante.
- P1: retirada na loja, entrega própria ou transportadora.
- P2: roteirização e rastreamento.

## 9. Fiscal
- P0: cadastro fiscal de empresa e produtos com validações.
- P0: camada de integração com provedor fiscal, sem acoplar regras do provedor ao domínio.
- P0: armazenar status, chave, protocolo, XML e eventos retornados, conforme contrato.
- P0: idempotência e tratamento de rejeições.
- P1: NF-e/NFC-e conforme elegibilidade, UF, operação e provedor.
- P1: importação de XML e apoio à entrada.
- P1: devoluções, cancelamentos, inutilização e contingência quando suportados.
- P1: exportação de documentos para contabilidade.
- P2: relatórios fiscais gerenciais e suporte a novos tributos/regras.
- Fiscal deve ser validado por especialista e provedor homologado; não presumir que toda empresa/MEI emite os mesmos documentos.

## 10. Marketplaces
- P0: modelo de conectores, credenciais, mapeamento de SKU, filas, logs e webhooks.
- P1: primeiro conector escolhido após pesquisa de demanda e validação de API.
- P1: sincronização de catálogo, estoque, preço, pedidos e status conforme capacidades do canal.
- P2: conciliação de taxas, fretes, devoluções e campanhas.

## 11. Dashboard e relatórios
- P0: vendas por período, canal, forma de pagamento e status.
- P0: saldo de estoque e produtos críticos.
- P0: contas a pagar/receber e caixa.
- P1: margem estimada, clientes e produtos mais vendidos.
- P1: comparação atacado/varejo e desempenho de vendedores.
- P2: BI, metas, previsões e IA conversacional.

## 12. SaaS
- P0: planos, assinaturas, período de teste, cobrança e status.
- P0: feature entitlements e limites configuráveis.
- P0: bloqueio gradual e política de acesso após inadimplência.
- P0: painel de superadministrador e auditoria.
- P1: add-ons e franquias.
- P1: faturas, notificações e portal do assinante.

## 13. Requisitos não funcionais
- Segurança: autenticação robusta, RBAC, isolamento tenant, criptografia em trânsito e segredos protegidos.
- Disponibilidade: metas definidas por plano; monitoramento e alertas.
- Performance: paginação, índices, cache seletivo e consultas limitadas.
- Escalabilidade: serviços stateless, filas para tarefas lentas e banco dimensionável.
- Acessibilidade: contraste, foco, labels e navegação por teclado.
- Responsividade: uso completo em telas pequenas.
- Observabilidade: logs estruturados, métricas, tracing e correlação.
- Recuperação: backups testados e plano de restauração.
- Portabilidade: exportação de dados do cliente em formatos comuns.
