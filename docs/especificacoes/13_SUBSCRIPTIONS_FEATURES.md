# 13 — Planos, assinaturas e controle de recursos

## Regra principal
Plano não cria uma versão separada do produto. Todos usam o mesmo código e a mesma loja virtual. Plano controla entitlements, limites, franquias, suporte e add-ons.

## Planos de referência (hipóteses)
- MEI: R$ 39,90/mês.
- Essencial: R$ 69,90/mês.
- Profissional: R$ 119,90/mês.
- Completo: R$ 199,90/mês.

Valores devem ser validados com pesquisa, custos e testes comerciais antes de publicação.

## Entitlement
Entitlement deve ser configurável por tenant e período:
- feature_key: `fiscal.issue_nfe`, `marketplace.connect`, `ecommerce.custom_domain`.
- enabled: boolean.
- limit: número ou null.
- usage_period: monthly/daily/lifetime.
- source: plan/addon/manual_trial.
- starts_at/ends_at.

## Loja virtual em todos os planos
Todos têm motor e estrutura-base, catálogo, carrinho, checkout e integração de pedidos/estoque. Diferenças podem incluir domínio próprio, campanhas, cupons, personalização ampliada, analytics, limites e integrações.

## Complementos
- Emissão fiscal por franquia/pacote ou plano.
- Conectores de marketplace por canal.
- Mensagens WhatsApp.
- Créditos de IA.
- Domínio e serviços de implantação.
- Armazenamento adicional.

## Regras de assinatura
- Trial com data de expiração.
- Cobrança recorrente por PSP.
- Webhook como confirmação de pagamento.
- Idempotência em eventos de cobrança.
- Período de tolerância configurável.
- Suspensão gradual, preservando exportação e acesso necessário aos dados conforme contrato/lei.
- Cancelamento e downgrade com tratamento de excedentes.
- Histórico de plano e faturas.
- Não apagar dados imediatamente por inadimplência.

## Exemplo inicial de matriz
A matriz é comercial e editável, não deve ficar hardcoded no frontend.
- MEI: cadastros, estoque básico, vendas, financeiro básico, loja virtual-base, 1 usuário.
- Essencial: PDV, compras, atacado/varejo, 2 usuários, recursos operacionais adicionais.
- Profissional: expedição, CRM, relatórios avançados, site/domínio conforme política, 5 usuários.
- Completo: recursos avançados, IA com franquia, até 10 usuários e integrações conforme contrato.
Fiscal deve ser disponibilizado conforme plano/franquia e elegibilidade; o perfil fiscal básico precisa existir para a operação correta.
