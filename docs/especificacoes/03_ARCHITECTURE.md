# 03 — Arquitetura técnica

## 1. Estratégia
Monólito modular com API central, workers assíncronos e conectores isolados por adaptadores. Evitar microsserviços no início. Separar módulos por domínio e impor dependências explícitas.

## 2. Stack proposta
- Frontend: React + TypeScript.
- UI: Tailwind CSS e biblioteca de componentes acessíveis.
- PWA: manifest, service worker, cache seletivo e estratégia offline controlada.
- Backend: Python + FastAPI.
- Persistência: PostgreSQL.
- Cache/filas: Redis.
- Workers: Celery ou Dramatiq; escolher um e padronizar.
- Arquivos: storage compatível com S3.
- Infra: Docker Compose para desenvolvimento; containers em VPS Linux para primeira produção.
- CI: GitHub Actions.
- Testes: pytest, Playwright e testes de contrato.
- Observabilidade: logs JSON, métricas e rastreamento; avaliar OpenTelemetry.

## 3. Componentes lógicos
1. Web/PWA do ERP.
2. Storefront público multi-loja.
3. API central.
4. Domínios: identidade, catálogo, estoque, preços, pedidos, POS, financeiro, compras, fiscal, expedição, CRM, SaaS.
5. Workers e agendadores.
6. Gateway de integrações.
7. Provedores externos: fiscal, pagamentos, mensagens, marketplaces.
8. Banco PostgreSQL e storage de objetos.
9. Console de administração SaaS.

## 4. Multi-tenancy
Modelo inicial: banco compartilhado e esquema compartilhado, com `tenant_id` obrigatório nas tabelas de negócio. PostgreSQL Row Level Security (RLS) como defesa adicional, além de escopo obrigatório no repositório/serviço.
- Resolver tenant a partir de sessão/token validado e domínio/slug; nunca confiar em `tenant_id` enviado livremente pelo cliente.
- Toda query de domínio deve aplicar contexto tenant.
- Índices compostos iniciando por tenant_id quando adequado.
- Unique constraints devem incluir tenant_id quando a unicidade for por empresa.
- Jobs e webhooks precisam carregar tenant_id verificado.
- Testes automatizados devem tentar ler, alterar e excluir dados de outro tenant.
- Superadmin deve usar fluxo separado, justificado e auditado.
- Avaliar banco/schema dedicado para clientes grandes apenas quando houver necessidade.

## 5. Limites entre domínios
- Vendas não atualizam saldo diretamente: geram movimentos/reservas através do serviço de estoque.
- Financeiro recebe títulos a partir de eventos de negócio, com idempotência.
- Fiscal recebe operações finalizadas e dados tributários versionados; retorno fiscal não deve duplicar venda.
- E-commerce e marketplaces criam pedidos por serviço comum de pedidos.
- Loja, PDV e marketplaces compartilham catálogo, preço e disponibilidade.
- Assinaturas SaaS controlam permissões/limites; não duplicar regras no frontend.

## 6. Eventos internos
Usar padrão transactional outbox para publicar eventos após commit.
Eventos sugeridos:
- ProductCreated/Updated
- StockMovementCreated
- StockReserved/Released
- OrderCreated/Confirmed/Cancelled
- PaymentRecorded/Refunded
- PurchaseReceived
- FiscalDocumentRequested/Authorized/Rejected/Cancelled
- ShipmentDispatched/Delivered
- SubscriptionChanged
- MarketplaceSyncRequested/Completed/Failed

Consumidores devem ser idempotentes. Mensagens podem ser entregues mais de uma vez.

## 7. Consistência
- Estoque: transações e bloqueio/controle de concorrência; não depender só de cache.
- Pedidos: estados explícitos e transições válidas.
- Pagamentos: registrar tentativa, confirmação externa e conciliação; não assumir sucesso pelo retorno do browser.
- Fiscal: persistir solicitação e resposta do provedor, correlacionar protocolo e chave.
- Integrações: retry exponencial com jitter, dead-letter queue e painel de falhas.

## 8. Segurança arquitetural
- OAuth2/OIDC ou autenticação de sessão segura; tokens curtos e refresh protegido.
- RBAC e permissões por ação.
- MFA para administradores e funções sensíveis.
- Rate limit, proteção contra abuso e validação de payload.
- Segredos no secret manager/variáveis protegidas, nunca no Git.
- Webhooks com assinatura, timestamp e proteção contra replay.
- Auditoria append-only para operações críticas.
- Criptografia TLS e criptografia de dados/backup em repouso quando suportado.

## 9. Estrutura de pastas sugerida
```text
/
  CLAUDE.md
  apps/
    web/                 # ERP administrativo e PDV
    storefront/          # lojas públicas multi-tenant
    api/                 # FastAPI
    worker/              # jobs e integrações
  packages/
    ui/
    api-client/
    shared-types/
  backend/
    app/
      core/
      modules/
        identity/
        tenants/
        catalog/
        pricing/
        inventory/
        customers/
        suppliers/
        sales/
        orders/
        pos/
        purchasing/
        finance/
        fiscal/
        fulfillment/
        ecommerce/
        marketplaces/
        crm/
        analytics/
        subscriptions/
        audit/
      integrations/
        fiscal/
        payments/
        messaging/
        marketplaces/
  migrations/
  infra/
  docs/
  scripts/
  tests/
```
Ajustar a estrutura após validar ferramentas e versões. Não criar pastas vazias sem plano de uso.
