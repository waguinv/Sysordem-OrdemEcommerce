# 07 — Especificação dos módulos

## Identidade e empresa
Onboarding simples; dados legais, endereços, configurações comerciais, usuários, papéis e permissões. Suportar MFA para perfis privilegiados.

## CRM e clientes
Cadastro, contatos, endereços, grupos, histórico de pedidos, observações, consentimentos e preferências de comunicação. Restringir acesso a dados pessoais por papel.

## Produtos e catálogo
SKU, EAN/GTIN, descrição, categoria, unidade, variações, imagens, custo, preços, status e atributos. Importação CSV com prévia, validação e relatório de erros.

## Preços atacado/varejo
Resolver preço por prioridade configurável: preço específico do cliente, lista vinculada, regra por quantidade, preço padrão. A prioridade deve ser documentada e testada. Guardar o preço final como snapshot no pedido. Descontos acima do limite exigem autorização.

## Estoque
Ledger de movimentações, saldo por depósito, reservas, transferências, contagem e ajuste. Estoque disponível = saldo físico - reservas válidas, com política de segurança. Permitir política de estoque negativo somente mediante ativação explícita, permissão e auditoria.

## Vendas e PDV
Fluxo rápido com busca por código, leitor, quantidade, preço autorizado, desconto, pagamentos, impressão/recibo e emissão fiscal quando configurada. Abertura/fechamento de caixa e conferência de valores. O modo offline deve ter escopo limitado, chaves idempotentes e reconciliação.

## Compras e recebimento
Cotação, ordem de compra, recebimento parcial/total, divergência de quantidade/custo, atualização de estoque e financeiro. Importação XML por serviço fiscal e associação assistida de itens.

## Financeiro
Títulos a pagar/receber, parcelas, baixa, estorno, categorias, centro de custo, caixa e fluxo. Integrações bancárias somente via APIs/arquivos autorizados. Não guardar credenciais bancárias em texto puro.

## Expedição
Fila por status, ondas de separação, responsável, conferência, embalagem, despacho e prova de entrega. Registrar falta/substituição e divergência com trilha.

## Dashboard
Indicadores com definição explícita: faturamento bruto, descontos, cancelamentos, receita líquida gerencial, custo, margem estimada, caixa e saldo. Evitar chamar margem estimada de lucro contábil.

## Fiscal
Orquestrar provedor externo, perfis tributários e documentos. A interface deve exibir status claro, rejeição, protocolo e próxima ação. Reprocessamento deve ser seguro e idempotente.

## Administração SaaS
Gestão de tenants, planos, feature entitlements, limites, cobrança, teste, inadimplência, suporte, auditoria e métricas de uso. A equipe SaaS não deve acessar dados do cliente sem permissão operacional registrada.

## IA (posterior)
Somente leitura inicialmente, com autorização por tenant, controle de custo, logs, explicação de fonte e aviso de que recomendações não substituem contador/consultor. Ações automáticas exigem políticas, aprovação e auditoria.
