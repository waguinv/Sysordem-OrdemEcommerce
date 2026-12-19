# ADR-0041 — Cadastro de produto por foto com IA

- **Situação:** aceita
- **Data:** 16/12/2026
- **Tarefa:** AI-001 (faixa A); tela na faixa B
- **Base:** ADR-0008 (IA: Claude Haiku 5.5 por padrão, atrás de adaptador, créditos por empresa), spec 07 ("IA
  somente leitura inicialmente, com controle de custo, logs e explicação"), regra 10 do `CLAUDE.md` (backend é
  autoridade para preço).

## Contexto

Cadastrar produto pelo celular é a parte mais lenta para o MEI. A ideia: tirar uma foto da peça e receber o cadastro
preenchido (nome, descrição, categoria, cores e tamanhos) para só revisar e pôr o preço.

## Decisões do dono (16/12/2026)

1. **Limite por empresa:** 30 fotos por mês no teste grátis e 300 no plano padrão. A Central pode mudar por plano,
   como os outros limites (ADR-0040).
2. **Teto da plataforma:** US$ 20 por mês somando todas as empresas. Atingiu, a IA pausa até o mês seguinte.

## Decisão

1. **A IA só sugere.** `POST /api/v1/ai/product-draft` recebe a foto e devolve um rascunho. Nada é gravado no
   catálogo; a pessoa revisa e salva pelo `POST /products` de sempre. **Preço e custo nunca vêm da IA.**
2. **A foto não é guardada.** É aberta e gravada de novo no servidor (sem metadados, como a localização), reduzida
   para no máximo 1568 px de lado e enviada à Anthropic. Nada dela vai para o armazenamento nem para o registro.
   Aceita PNG, JPEG e WebP de até 5 MB.
3. **Modelo:** Claude Haiku 5.5 (`claude-haiku-5-5`), US$ 0,10 / 0,50 por milhão de tokens de entrada e de saída.
   Usa saída estruturada (JSON validado pelo formato do rascunho) e um texto de instruções fixo com cache. O custo
   estimado por foto fica abaixo de US$ 0,005.
4. **Adaptador.** `AIProvider` com a implementação Anthropic (SDK oficial `anthropic`). Os testes usam um provedor
   falso; nenhum teste chama a Anthropic. A chave fica em `API_ANTHROPIC_API_KEY`, só no `.env.producao` do servidor.
   Sem chave, a IA fica indisponível (503 `ia_indisponivel`) e o painel esconde o botão.
5. **Limites.**
   - Por empresa: limite `ia_fotos_mes` do plano (402 `limite_do_plano`). A contagem é feita só quando a IA
     responde: foto recusada ou erro da Anthropic não conta.
   - Da plataforma: soma do custo do mês (horário de Brasília) contra `API_AI_MONTHLY_BUDGET_USD` (padrão 20).
     Passou do teto, 503 `ia_indisponivel` até o dia 1º.
   - Empresa com a cobrança bloqueada: 402 `assinatura_bloqueada` (é um cadastro novo, ADR-0040).
6. **Registro de custo por chamada** (tabela `ai_usage`): empresa, tipo, modelo, tokens de entrada, saída e cache,
   custo em micro-dólares, resultado e data. Não guarda a foto, o texto da resposta nem dado pessoal.
7. **Avisos para a revisão.** O rascunho traz `notes` (ex.: "marca não identificada") e casa categoria e atributos
   com os que a empresa já tem, pelo nome.

## Implementação (parte 2, 19/12/2026)

- Rotas no ar: `POST /ai/product-draft` e `GET /ai/usage` (`ai/router.py`), adaptador `ai/provider.py`, regras em
  `ai/service.py`, migração `0027` (tabelas `ai_usage` e `ai_platform_months`, limites 30 e 300 nos planos).
- Pedido à Anthropic: Claude Haiku 5.5, `effort: low`, `output_config.format` com o esquema do rascunho, texto de
  instruções fixo com `cache_control`; os nomes das categorias e atributos da empresa vão na mensagem, depois da foto.
  Sem `temperature` (a versão nova da API recusa). Tempo máximo 45 s e uma nova tentativa automática do SDK.
- **Resposta sem rascunho** (foto sem produto, recusa, resposta cortada ou fora do formato): 422 `ia_sem_resultado`;
  o custo entra no teto da plataforma (`outcome = sem_resultado`), mas **não** conta no limite da empresa.
- A chamada à IA acontece com a transação do banco já fechada (não segura conexão por vários segundos). Duas fotos
  ao mesmo tempo na mesma empresa podem passar do limite por uma; o teto da plataforma continua valendo.
- A API da Central passou a manter um limite **ausente** do envio como estava (antes virava "sem limite"), para que
  uma Central que ainda não conhece `ia_fotos_mes` não tire o limite da IA ao gravar os planos.

## Consequências

- Custo previsível: no pior caso, US$ 20 por mês para a plataforma inteira.
- A tela da faixa B ganha "Cadastrar por foto" na criação de produto, escondido quando `GET /ai/usage` diz
  `available: false`.
- **NÃO verificado até a parte 2 estar no ar com a chave:** qualidade das sugestões em fotos reais e o custo real por
  foto. A primeira medição usa fotos de teste, sem dados de clientes.
