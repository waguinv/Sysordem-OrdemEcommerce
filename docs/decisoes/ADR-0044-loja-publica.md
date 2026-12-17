# ADR-0044 — Loja pública: vitrine, busca e sacola sem login

- **Situação:** aceita
- **Data:** 16/12/2026
- **Tarefa:** WEB-001 (API na faixa A, telas na faixa B)
- **Base:** ADR-0006 (loja em `/{loja}` com renderização no servidor), ADR-0014 (marca por tokens), ADR-0016 (RLS),
  ADR-0040 (situação da empresa), spec 08 (e-commerce) e 06 (contratos).

## Contexto

O painel já cadastra produtos, grade, preços e a marca, mas a loja virtual não tinha nenhuma rota sem login. A loja
precisa mostrar o catálogo de uma empresa a qualquer pessoa, sem nunca revelar dados de outra empresa, de clientes ou
de custos.

## Decisão

1. **Rotas sem login** em `/api/v1/storefront/{slug}`. O `slug` é o endereço da empresa (já único e com palavras
   reservadas, como `app` e `entrar`). A empresa é achada pelo `slug` **no servidor** e só então o contexto de RLS
   é ligado com ela; nenhum identificador de empresa vem do navegador.
   - `GET /storefront/{slug}`: nome, marca publicada (tokens) e categorias que têm produto à venda.
   - `GET /storefront/{slug}/products`: vitrine com busca (`q`), filtro por categoria e página por cursor.
   - `GET /storefront/{slug}/products/{code}`: produto pelo código (o número curto que aparece no painel),
     com as opções da grade e cada variante.
   - `POST /storefront/{slug}/cart/quote`: confere a sacola guardada no aparelho e devolve preço, disponibilidade
     e subtotal calculados no servidor.
   - `GET /storefront/{slug}/assets/{asset_id}`: imagens da marca **publicada** (o rascunho nunca aparece).
2. **O que aparece:** só produto `ativo` com ao menos uma variante `ativa`. Variante esgotada aparece como
   indisponível (a pessoa vê a grade inteira), sem mostrar a quantidade em estoque. Nunca aparecem: custo, SKU,
   código de barras, fornecedor, estoque exato, listas de preço por cliente.
3. **Disponível** = saldo do depósito principal menos reservas válidas, maior que zero. A leitura não cria o
   depósito: empresa sem depósito tem tudo indisponível.
4. **Preço:** o da variante (varejo). Na sacola, o servidor usa o mesmo cálculo do painel (`pricing.quote`), então
   a regra de atacado por quantidade mínima vale também na loja. Lista personalizada de cliente não se aplica
   (não há login de cliente nesta etapa). O navegador nunca envia preço.
5. **Sacola** fica no aparelho (sem conta de cliente e sem gravar nada no servidor). A conferência ajusta, item a
   item: `ok`, `ajustado` (quantidade reduzida ao disponível, com `max_quantity`) ou `indisponivel` (variante
   inativa, esgotada, de outra loja ou inexistente: mesma resposta, para não revelar nada). Quantidades inteiras de
   1 a 99, até 50 itens diferentes. A reserva de estoque acontece só no pedido (WEB-002).
6. **Situação da empresa (ADR-0040):** `SUSPENDED` tira a loja do ar (404 `loja_nao_encontrada`, igual a endereço
   inexistente). `BLOCKED` por cobrança **não** afeta a loja: ela segue vendendo.
7. **Proteções:** a conferência da sacola exige o cabeçalho CSRF (como toda rota que recebe corpo) e tem limite por
   IP; sem o Redis ela falha fechada (503). As leituras saem com `Cache-Control: public, max-age=60` para o app web
   e o nginx poderem guardar por um minuto. Nenhuma rota grava auditoria nem log com dado pessoal (não há).
8. **Fora desta etapa:** foto de produto (o catálogo ainda não guarda fotos; a vitrine usa a inicial do produto
   sobre a cor da marca), checkout e página do pedido (WEB-002), domínio próprio e PWA por loja (WEB-002).

## Consequências

- A loja inteira é lida por cinco rotas pequenas e sem estado, fáceis de guardar em cache.
- O isolamento depende da mesma RLS do painel; os testes cobrem `slug` de uma empresa tentando ler produto,
  variante e imagem de outra.
- Quando entrarem fotos de produto, a vitrine e o produto ganham um campo de imagem sem quebrar o contrato.
