# 06 — Contratos de API

## Convenções
- Prefixo `/api/v1`.
- JSON UTF-8.
- OpenAPI publicado em ambiente protegido ou com dados não sensíveis.
- IDs opacos.
- Paginação por cursor ou page/limit com limite máximo.
- Filtros e ordenação allowlisted.
- Erros em formato consistente: `code`, `message`, `details`, `request_id`.
- `Idempotency-Key` em operações de criação sensíveis.
- Datas ISO 8601; dinheiro como string decimal ou inteiro em unidade mínima, documentado.
- Nunca aceitar tenant_id como autoridade do cliente.

## Endpoints indicativos
### Sessão e tenant
- POST `/auth/login`
- POST `/auth/refresh`
- POST `/auth/logout`
- GET `/me`
- GET `/me/permissions`
- POST `/tenants` (onboarding/fluxo autorizado)

### Cadastros
- GET/POST `/products`
- GET/PATCH `/products/{id}`
- GET/POST `/customers`
- GET/POST `/suppliers`
- GET/POST `/warehouses`

### Estoque
- GET `/inventory/balances`
- POST `/inventory/movements`
- POST `/inventory/reservations`
- POST `/inventory/counts`
- POST `/inventory/transfers`

### Preços
- GET/POST `/price-lists`
- POST `/price-rules`
- GET `/products/{id}/price?customer_id=...&quantity=...`

### Pedidos e vendas
- POST `/orders`
- GET `/orders`
- GET `/orders/{id}`
- POST `/orders/{id}/confirm`
- POST `/orders/{id}/cancel`
- POST `/orders/{id}/payments`
- POST `/pos/sessions/open`
- POST `/pos/sales`

### Compras e financeiro
- POST `/purchase-orders`
- POST `/goods-receipts`
- GET/POST `/finance/payables`
- GET/POST `/finance/receivables`
- POST `/finance/transactions/{id}/settle`

### Fiscal
- POST `/fiscal/documents`
- GET `/fiscal/documents/{id}`
- POST `/fiscal/documents/{id}/cancel` (apenas se permitido)
- POST `/fiscal/imports/xml`
- GET `/fiscal/events`

### E-commerce
- GET `/storefront/{store_slug}/catalog`
- POST `/storefront/{store_slug}/carts`
- POST `/storefront/{store_slug}/checkout`
- GET `/storefront/{store_slug}/orders/{public_token}`

### Marketplace
- POST `/marketplace/accounts/connect`
- GET `/marketplace/accounts`
- POST `/marketplace/accounts/{id}/sync`
- GET `/marketplace/sync-jobs`
- POST `/webhooks/{provider}`

### SaaS
- GET `/plans`
- POST `/subscriptions/checkout`
- GET `/subscriptions/current`
- GET `/admin/tenants` (superadmin)

## Regras
- Validar autorização no servidor em cada endpoint.
- Aplicar tenant scope antes de carregar recursos.
- Não expor stack trace.
- Rate-limit em login, checkout, webhooks e endpoints públicos.
- Webhook deve validar assinatura e deduplicar evento.
- Documentar códigos de erro e estados.
