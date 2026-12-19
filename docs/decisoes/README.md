# Índice de decisões (ADRs)

| ADR | Decisão | Onde está |
|---|---|---|
| 0001 | Monólito modular inicial | [ADR-0001](ADR-0001-modular-monolith.md) |
| 0002 | Loja virtual unificada para todos os planos | [ADR-0002](ADR-0002-unified-storefront.md) |
| 0003 | Adaptadores de marketplace | [ADR-0003](ADR-0003-marketplace-adapters.md) |
| 0004 | Abstração de provedor fiscal | [ADR-0004](ADR-0004-fiscal-provider-abstraction.md) |
| 0005 | Ledger de estoque | [ADR-0005](ADR-0005-stock-ledger.md) |
| 0006 | Frontend único em TypeScript com renderização no servidor | [DECISOES_E_PLANO §2](../analise/DECISOES_E_PLANO.md#adr-0006--frontend-único-em-typescript-com-renderização-no-servidor) |
| 0007 | n8n self-hosted na VPS, em modo fila | [DECISOES_E_PLANO §2](../analise/DECISOES_E_PLANO.md) |
| 0008 | IA de menor custo com roteamento por tarefa | [DECISOES_E_PLANO §2](../analise/DECISOES_E_PLANO.md) |
| 0009 | Pagamentos por adaptador (PSP-agnóstico) | [DECISOES_E_PLANO §2](../analise/DECISOES_E_PLANO.md) |
| 0010 | Maquininha: registro manual agora, integração por adaptador | [DECISOES_E_PLANO §2](../analise/DECISOES_E_PLANO.md) |
| 0011 | WhatsApp em dois modos (wa.me e API oficial) | [DECISOES_E_PLANO §2](../analise/DECISOES_E_PLANO.md) |
| 0012 | Catálogo genérico com vestuário como primeiro segmento | [DECISOES_E_PLANO §2](../analise/DECISOES_E_PLANO.md) |
| 0013 | Expedição mobile com conferência por leitura | [19_EXPEDICAO_SPEC](../especificacoes/19_EXPEDICAO_SPEC.md) |
| 0014 | Identidade visual por empresa | [20_IDENTIDADE_VISUAL_SPEC](../especificacoes/20_IDENTIDADE_VISUAL_SPEC.md) |
| 0015 | Login por sessão em cookie e ligação web ↔ API pela mesma origem | [ADR-0015](ADR-0015-sessao-e-ligacao-web-api.md) |
| 0016 | Isolamento entre empresas com RLS e papéis separados no banco | [ADR-0016](ADR-0016-rls-e-papeis-do-banco.md) |
| 0017 | Papéis fixos com catálogo de permissões no código | [ADR-0017](ADR-0017-papeis-e-permissoes.md) |
| 0018 | Catálogo com grade: produto, variante e atributos por empresa | [ADR-0018](ADR-0018-catalogo-com-grade.md) |
| 0019 | Estoque: ledger por variante, saldo transacional e reserva com validade | [ADR-0019](ADR-0019-estoque-ledger-e-reserva.md) |
| 0020 | Preços: varejo, atacado por mínimo de peças e listas de preço | [ADR-0020](ADR-0020-precos-atacado-e-listas.md) |
| 0021 | Clientes e fornecedores: cadastro mínimo, dado pessoal por papel e anonimização | [ADR-0021](ADR-0021-clientes-e-fornecedores.md) |
| 0022 | Pedidos: orçamento, fechamento com reserva e estados | [ADR-0022](ADR-0022-pedidos-e-estados.md) |
| 0023 | Pagamentos: cada loja escolhe o provedor; Pix pelo Mercado Pago primeiro, conectado em 1 clique (altera o ADR-0009) | [ADR-0023](ADR-0023-pagamentos-pix-mercadopago.md) |
| 0024 | Worker: agendador simples no mesmo código da API (vencimentos) | [ADR-0024](ADR-0024-worker-rotinas-agendadas.md) |
| 0025 | Marca por empresa: rascunho, versões, tokens com contraste automático e imagens em S3 | [ADR-0025](ADR-0025-marca-por-empresa.md) |
| 0026 | Código interno EAN-13 (prefixo 20) para toda variante, sequência por empresa que nunca se repete | [ADR-0026](ADR-0026-codigo-interno.md) |
| 0027 | WhatsApp por link (wa.me) atrás do MessagingProvider; texto montado no servidor | [ADR-0027](ADR-0027-whatsapp-por-link.md) |
| 0028 | Convites e recuperação de senha por e-mail (SMTP genérico com Brevo no plano gratuito, token de uso único fora da URL) | [ADR-0028](ADR-0028-convites-e-recuperacao-de-acesso.md) |
| 0029 | Cartão de crédito pelo Mercado Pago: token do formulário seguro, parcelas, recusa com motivo resumido | [ADR-0029](ADR-0029-cartao-mercadopago.md) |
| 0030 | Expedição parte A: tarefa de separação automática, leitura, faltas com decisão do gestor, conferência e volumes | [ADR-0030](ADR-0030-separacao-e-conferencia.md) |
| 0031 | Expedição parte B: romaneio de despacho por leitura dos volumes e código de retirada no balcão | [ADR-0031](ADR-0031-romaneio-e-retirada.md) |
| 0032 | Frete parte 1: conexão com o Melhor Envio (OAuth) e cotação por volumes; etiqueta só depois do sandbox | [ADR-0032](ADR-0032-frete-melhor-envio.md) |
| 0033 | Implantação no servidor compartilhado: Compose próprio (lojavirtual), nginx do servidor, atualização automática com CI aprovado | [ADR-0033](ADR-0033-implantacao-servidor-compartilhado.md) |
| 0034 | Formas de entrega escolhidas por cada empresa: retirada, entrega própria por faixas de CEP e transportadora, com frete grátis | [ADR-0034](ADR-0034-formas-de-entrega-por-empresa.md) |
| 0035 | PDV: um caixa por empresa (abertura, sangria, suprimento, fechamento cego) e venda rápida com várias formas de pagamento e troco | [ADR-0035](ADR-0035-pdv-caixa-e-venda-rapida.md) |
| 0036 | Automações: eventos assinados (HMAC) na caixa de saída, entregues pelo worker ao n8n que já existe no servidor | [ADR-0036](ADR-0036-automacoes-eventos-assinados-n8n.md) |
| 0037 | Suporte padrão SysOrdem: chamados assinados para a Central (caixa de saída) e situação e resposta de volta | [ADR-0037](ADR-0037-suporte-padrao-sysordem-chamados.md) |
| 0038 | Suporte remoto pelo SysOrdem Remote Support: link assinado da página de suporte, sem guardar o link | [ADR-0038](ADR-0038-suporte-remoto-pelo-remote-support.md) |
| 0039 | Verificação em duas etapas: código de aplicativo autenticador (TOTP), códigos de recuperação e segunda etapa exigida em pagamentos, equipe e anonimização | [ADR-0039](ADR-0039-verificacao-em-duas-etapas.md) |
| 0040 | Planos, limites e cobrança pela Central: cadastro aberto com teste de 14 dias, loja segue vendendo no atraso, API `sysordem.product.admin/v1` | [ADR-0040](ADR-0040-planos-limites-e-cobranca-pela-central.md) |
| 0041 | Cadastro de produto por foto com IA: só sugere, foto não guardada, 30/300 fotos por mês, teto de US$ 20 na plataforma | [ADR-0041](ADR-0041-cadastro-de-produto-por-foto-com-ia.md) |
| 0042 | Dashboard de gestão: uma rota, definições fixas (receita líquida gerencial, margem estimada), comparação com o período anterior, custo só com `custos.ver` | [ADR-0042](ADR-0042-dashboard-de-gestao.md) |
| 0043 | Cadastro aberto: `POST /auth/signup` cria só a conta (com sessão), 409 para e-mail existente, limites por IP e e-mail, interruptor `API_SIGNUP_ENABLED` | [ADR-0043](ADR-0043-cadastro-aberto.md) |
| 0044 | Loja pública: rotas sem login por `slug`, só produto ativo, sem custo nem estoque exato, sacola no aparelho conferida no servidor, empresa suspensa sai do ar | [ADR-0044](ADR-0044-loja-publica.md) |
| 0045 | Finalização do pedido na loja: preço e frete do servidor, total conferido, cliente sem ligar ao cadastro, Pix online ou combinar pelo WhatsApp, página do pedido por código secreto | [ADR-0045](ADR-0045-finalizacao-do-pedido-na-loja.md) |
| 0046 | Contas a pagar e a receber: parcelas, baixa parcial, estorno como lançamento novo, cancelar só sem pagamento, financeiro só para dono e administrador | [ADR-0046](ADR-0046-contas-a-pagar-e-receber.md) |

Novas decisões que mudem arquitetura ou stack entram como `ADR-00NN-titulo.md` nesta pasta, em PR dedicado (regra do `CLAUDE.md`).
