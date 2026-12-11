# 18 — Critérios globais de aceite

Uma funcionalidade só pode ser considerada concluída quando:
- Requisito e regra de negócio estão documentados.
- Usuário autorizado consegue executar o fluxo.
- Usuário não autorizado é bloqueado no backend.
- Tenant não acessa dados de outro tenant.
- Validações e erros são claros.
- Operações críticas são transacionais e idempotentes.
- Auditoria registra ator, data, origem e motivo.
- Testes unitários e integração cobrem cenários principais e negativos.
- Migrações estão versionadas.
- Interface funciona em celular e desktop.
- Estados de loading, vazio e erro existem.
- Logs não expõem dados sensíveis.
- Documentação foi atualizada.
- Build e CI passam.

## Aceite da loja virtual
- Todos os planos usam a mesma base e experiência estrutural.
- Catálogo, preço e estoque são centralizados.
- Checkout revalida preço e disponibilidade no backend.
- Pagamento é confirmado por webhook validado.
- Pedido entra no fluxo central sem duplicidade.

## Aceite fiscal
- Provedor e cobertura documentados.
- Perfil fiscal validado.
- Homologação executada.
- Rejeição, timeout e duplicidade testados.
- XML/protocolo/eventos armazenados conforme obrigação.
- Especialista fiscal revisou os cenários.

## Aceite marketplace
- API oficial e escopos verificados.
- Credenciais protegidas.
- Webhooks validados e deduplicados.
- Estoque concorrente testado.
- Falhas e reprocessamento observáveis.
