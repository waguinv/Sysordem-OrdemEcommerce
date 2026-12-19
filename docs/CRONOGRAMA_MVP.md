# Cronograma até o MVP completo

Feito em 17/12/2026, a partir do ritmo real (servidor de 11 a 15/12; telas desde 16/12).
Meta oficial continua 31/01/2027; este cronograma mira **05/01/2027**, com folga.
Cada etapa termina com testes, conferência no celular, merge com CI aprovado e versão no ar.
Ao concluir uma etapa, marque aqui a situação e a versão.

## Etapas de desenvolvimento

| # | Datas | Etapa | Tarefas | Situação |
|---|---|---|---|---|
| 1 | 17–18/12 | **Pedidos no painel:** lista com filtros, detalhe, confirmar, mudar situação, cancelar, registrar pagamento, WhatsApp do cliente | PNL-001 | **feita** em 17/12 (PR #90) |
| 2 | 19/12 | **Clientes e fornecedores:** lista, busca, cadastro, edição, anonimizar (LGPD) | PNL-002 | **feita** em 18/12 (PRs #92 e #93), conferida no celular |
| 3 | 20/12 | **Estoque e preços:** saldos, entrada, ajuste e estorno; tabelas de preço atacado/varejo | PNL-003 | **feita** em 18/12 (PRs #94 e #95), conferida no celular |
| 4 | 21–22/12 | **Configurações:** dados da empresa, conectar Mercado Pago e Melhor Envio, formas e faixas de entrega, WhatsApp, prazos de pedido, automações | PNL-004 | **feita** em 18/12 (PRs #96 e #97), conferida no celular; conectar Mercado Pago e Melhor Envio aguarda as contas |
| 5 | 23–24/12 | **Expedição:** separação, conferência, leitura pela câmera, romaneio, retirada, etiquetas de volume e de produto | FUL-002, FUL-003 | **feita** em 18/12 (PRs #98 e #99), conferida no celular; leitura pela câmera só onde o navegador lê código de barras (Chrome/Android), no iPhone vale leitor USB/Bluetooth ou digitar; impressão em papel não testada |
| – | 25/12 | Natal (sem trabalho planejado) | | |
| 6 | 26/12 | **Caixa (PDV) no celular:** abrir e fechar caixa, venda rápida, sangria/suprimento, recibo com a marca | POS-002 | **feita** em 19/12 (PRs #101 e #102), conferida no celular sem abrir caixa na empresa real; venda real e impressão do recibo em papel não testadas |
| 7 | 27/12 | **Suporte e conta:** Preciso de ajuda, Meus chamados, suporte remoto, verificação em duas etapas, equipe e convites, plano contratado | SUP-002, PNL-005 | **feita** em 19/12 (PRs #103 e #104), conferida no celular sem abrir chamado, ativar a verificação nem convidar; Central, suporte remoto, leitura do QR por aplicativo real e e-mail de convite não testados de ponta a ponta |
| 8 | 28/12 | **Produto por foto com IA:** servidor (hoje responde "não implementado") e tela | AI-001 (2/2), AI-001 tela | **feita** em 19/12 (PRs #105 e #106); tela conferida no celular com respostas simuladas; chamada real ao Claude não testada: depende da chave `API_ANTHROPIC_API_KEY` no servidor (até lá o botão fica escondido) |
| 9 | 29–30/12 | **Contas a pagar e receber:** contrato, servidor e telas | FIN-001 | **feita** em 19/12 (PRs #107 e #108); telas conferidas no celular com respostas simuladas; ficou para depois: venda e compra gerarem conta sozinhas, centro de custo, recorrência e o financeiro no painel de gestão (ADR-0046) |
| 10 | 31/12 e 02/01 | **Acessibilidade e testes de ponta a ponta** dos fluxos principais (comprar na loja, vender no caixa, separar e despachar) | A11Y-001 | próxima |
| – | 01/01 | Ano-novo (sem trabalho planejado) | | |
| 11 | 03–05/01 | **Revisão geral e folga:** passeio completo em produção com uma loja de teste, correções, documentação | – | pendente |

**Marco:** sistema completo em **05/01/2027**. Atraso de até 3 dias ainda cabe na folga da etapa 11.

## O que depende do dono (em paralelo)

| Até | Item |
|---|---|
| 20/12 | Guardar fora do servidor a chave `backup.key` e uma cópia do backup |
| 22/12 | Definir o preço dos planos (para a cobrança pela Central) |
| 22/12 | Pedir ao Mercado Pago a conta de produção (homologação pode levar dias) |
| 27/12 | Conta real no Melhor Envio, se for usar transportadora |
| 30/12 | Enviar os rascunhos de termos e privacidade para revisão jurídica |
| 05/01 | Busca de marca "Ordem+" no INPI |
| fim do projeto | Voltar o repositório do GitHub para privado |

**Primeiro cliente real:** até 15/01/2027, se Mercado Pago de produção e revisão jurídica estiverem prontos.

## Fora do MVP (já decidido)
Nota fiscal (FIS-001/002), marketplaces (MKT-001/002), maquininha integrada (POS-003), compras (PUR-001), assistente de IA (AI-002).
