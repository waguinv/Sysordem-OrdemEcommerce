# 09 — Integrações com marketplaces

## Objetivo
Deixar o produto tecnicamente preparado para conectar canais externos quando o cliente solicitar/contratar. A preparação arquitetural faz parte da fundação; cada conector será implementado após validar demanda, API oficial, requisitos e custos.

## Canais potenciais
- Mercado Livre.
- Shopee.
- Amazon.
- Magalu.
- Outros canais conforme demanda.

Não presumir disponibilidade de endpoint, permissão, aprovação ou paridade de recursos. Validar documentação oficial e termos de cada parceiro antes de estimar ou codificar.

## Arquitetura de conectores
Definir interface comum `MarketplaceConnector` com capacidades declaradas:
- authorize/connect
- refresh_credentials
- pull_catalog
- publish_listing
- update_price
- update_inventory
- pull_orders
- update_order_status
- pull_financial_events (se API permitir)
- handle_webhook
- reconcile

Cada provedor implementa apenas capacidades suportadas. Não simular recursos ausentes.

## Modelo de dados
MarketplaceAccount, MarketplaceCredentialRef, MarketplaceListing, ExternalProductMapping, ExternalOrder, ExternalOrderItem, SyncJob, WebhookEvent, ChannelPrice, ChannelInventoryPolicy.

## Regras de sincronização
- SKU interno ↔ item externo com mapeamento explícito.
- Estoque central com buffer/estoque de segurança por canal.
- Reservar estoque quando houver evento válido conforme política do canal.
- Processar webhooks e também reconciliação periódica.
- Deduplicar por provider + external_event_id.
- Retry exponencial, dead-letter e painel de erros.
- Não sobrescrever preço/descrição sem regra de propriedade do campo.
- Preço por canal pode divergir do preço da loja própria.
- Pedido externo entra pelo serviço central de pedidos com `sales_channel`.
- Taxas, frete, descontos e repasses devem ser registrados separadamente quando disponíveis.

## Segurança
- OAuth ou mecanismo oficial.
- Tokens cifrados, rotacionáveis e nunca em logs.
- Escopos mínimos.
- Validar assinatura de webhook.
- Proteger contra replay.
- Revogar conexão e apagar/anonimizar credenciais conforme obrigação.

## UX
Central de Integrações mostra: canal, estado da conexão, última sincronização, falhas, produtos vinculados, pedidos e ação de reconectar. Cliente deve entender quais recursos dependem de plano/add-on.

## Implementação por etapas
1. Framework, modelos e mocks de contrato.
2. Testes de contrato e simulador.
3. Selecionar primeiro canal por demanda.
4. Implementar sandbox/homologação.
5. Teste de estoque concorrente, pedidos duplicados e falha de webhook.
6. Lançar como add-on/serviço.
