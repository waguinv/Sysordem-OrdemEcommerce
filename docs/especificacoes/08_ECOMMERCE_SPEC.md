# 08 — Loja virtual unificada

## Princípio inegociável
Todos os planos utilizam o mesmo motor, arquitetura, qualidade técnica, responsividade e estrutura-base de loja virtual. Não manter forks por plano. Planos controlam recursos, limites, franquias, personalização e add-ons via entitlements.

## Recursos comuns a todos
- URL pública e identificador de loja.
- Layout responsivo e acessível.
- Logotipo, cores, banners dentro do sistema de temas.
- Página inicial, catálogo, categorias, busca e página de produto.
- Carrinho, checkout e confirmação de pedido.
- Cadastro/login de consumidor conforme política.
- Política de privacidade, termos e informações comerciais.
- Estoque/preço obtidos de serviços centrais.
- Pedido criado no mesmo domínio de pedidos do ERP.
- SEO técnico básico, sitemap e metadados essenciais.
- Integração com provedor de pagamento seguro.
- Configuração de retirada/entrega disponível conforme plano.

## Recursos controlados por plano
- Quantidade de temas e opções avançadas de personalização.
- Domínio próprio e certificados/gestão de DNS.
- Cupons, campanhas e descontos progressivos.
- Recuperação de carrinho.
- Regras de atacado e listas especiais.
- Relatórios avançados e analytics.
- Integrações de marketing.
- Limites de produtos, imagens, pedidos ou armazenamento, se comercialmente necessários.
- Suporte e SLA.

## Regras de negócio
- Uma única fonte de preço e estoque.
- Não confiar em preço enviado pelo navegador; recalcular no backend no checkout.
- Revalidar disponibilidade no momento de confirmar pedido.
- Reservar estoque com expiração e liberar reserva quando pagamento expirar/cancelar.
- Aplicar preço atacado conforme quantidade, cliente autenticado e regra vigente.
- Snapshot de preço, endereço e descrição no pedido.
- Taxas de entrega e prazo informados antes da confirmação.
- Não armazenar dados de cartão; usar tokenização do PSP.
- Webhooks de pagamento validados e idempotentes.
- Evitar revelar dados de clientes ou pedidos entre lojas.
- Separar storefront público do painel administrativo.

## UX
- Mobile-first, carregamento rápido, busca clara, compra com poucos passos.
- Acessibilidade e mensagens de erro úteis.
- Estados vazios e indisponibilidade de produto tratados.
- Não ocultar custos obrigatórios até o fim do checkout.
