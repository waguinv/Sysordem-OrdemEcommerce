# 04 — Modelo de domínio

Este documento é um mapa lógico inicial, não substitui o diagrama ER final.

## Entidades centrais
- Tenant: empresa assinante.
- Branch: filial/unidade.
- User, Role, Permission, UserRole.
- Subscription, Plan, Feature, PlanEntitlement, UsageCounter.
- Customer, Supplier, Address, Contact.
- Product, ProductVariant, Category, Brand, UnitOfMeasure, ProductBarcode.
- PriceList, PriceRule, CustomerPriceList.
- Warehouse, StockBalance, StockMovement, StockReservation, StockCount.
- SalesOrder, SalesOrderItem, OrderPayment, OrderStatusHistory.
- CashRegister, CashSession, CashMovement.
- PurchaseOrder, PurchaseOrderItem, GoodsReceipt.
- AccountReceivable, AccountPayable, FinancialTransaction, CostCenter, FinancialCategory.
- FiscalProfile, TaxClassification, TaxRuleVersion, FiscalDocument, FiscalEvent.
- Storefront, StorefrontTheme, Cart, CartItem, Coupon.
- MarketplaceAccount, MarketplaceListing, ExternalOrder, SyncJob, WebhookEvent.
- Shipment, ShipmentItem, DeliveryProof.
- AuditLog, OutboxEvent, IntegrationCredentialReference.

## Regras de modelagem
1. Todas as entidades de negócio pertencem a tenant, diretamente ou por relação protegida.
2. `tenant_id` é obrigatório em tabelas de domínio multiempresa.
3. Identificadores internos UUID/ULID; identificadores externos separados.
4. Dinheiro: Decimal/numeric, nunca float. Guardar moeda ISO 4217.
5. Quantidade: decimal com escala adequada para unidades fracionadas.
6. Datas: persistir instantes em UTC e apresentar no fuso do tenant; datas fiscais seguem regras específicas.
7. Soft delete apenas onde fizer sentido; registros financeiros/fiscais devem ser estornados/cancelados por eventos, não apagados.
8. Toda alteração crítica registra ator, data, origem e motivo.
9. SKU/código de barras pode ter unicidade por tenant, não global.
10. Preço aplicado deve ser copiado para o item do pedido como snapshot, preservando histórico.

## Estoque
`StockMovement` é o livro de movimentações. `StockBalance` é projeção/cache transacional atualizável e reconciliável.
Campos indicativos: tenant_id, product_id, warehouse_id, movement_type, quantity_delta, unit_cost, source_type, source_id, idempotency_key, created_by, created_at.
Não editar movimento confirmado; corrigir com movimento reverso e novo movimento.

## Pedidos
Estados indicativos: draft, pending_payment, confirmed, picking, packed, dispatched, delivered, cancelled, returned, partially_returned.
Validar transições por serviço. Um pedido deve guardar canal de origem, preços, impostos/valores retornados pelo provedor quando aplicável e snapshots de endereço/cliente.

## Fiscal
Separar operação comercial de documento fiscal. Uma venda pode existir antes da autorização fiscal; status fiscal próprio: not_requested, queued, processing, authorized, rejected, cancelled, contingency, failed. Respeitar regras legais e do provedor.

## Integrações
Credenciais externas devem ser guardadas cifradas ou em secret manager, referenciadas por ID. Não guardar token em logs. `SyncJob` guarda tentativas, cursor, resultado resumido e erro sanitizado.
