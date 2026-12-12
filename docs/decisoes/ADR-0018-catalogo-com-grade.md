# ADR-0018 — Catálogo com grade: produto, variante e atributos por empresa

**Status:** proposta (11/12/2026) · **Faixa:** A · **Relacionadas:** ADR-0012, ADR-0016, ADR-0017, specs 02, 04, 05, 06, 07 · **Tarefa:** CAT-001

## Contexto
O ADR-0012 decidiu que o catálogo é genérico, com variações por atributos configuráveis, e que *Vestuário* é o primeiro modelo de segmento. Estoque, preço e código de barras ficam por variante. Esta ADR fixa como isso vira tabelas e rotas, para a faixa B montar o cadastro pelo celular (CAT-003) e as tarefas seguintes (CAT-002, INV-001 e PRI-001) partirem do mesmo modelo.

## Decisão

### Modelo
1. **Todo produto tem pelo menos uma variante.** Produto sem grade tem uma variante sem atributos. Estoque, preço e código de barras sempre apontam para uma variante, e nenhuma regra precisa tratar o caso "produto sem variação" à parte.
2. **Atributos e valores são da empresa** (`Tamanho`: PP, P, M…; `Cor`: Azul, Preto…), com ordem definida pelo lojista e cor de amostra (`#RRGGBB`) opcional por valor. Nome de atributo e valor dentro do atributo são únicos na empresa, sem diferenciar maiúsculas.
3. **Produto escolhe até 3 atributos** e quais valores usa. A grade é o produto cartesiano dos valores escolhidos, com no máximo 200 variantes por produto. Não se troca a lista de atributos de um produto já criado; dá para acrescentar combinações depois (ex.: um tamanho novo).
4. **Modelos de segmento ficam no código** (como o catálogo de permissões). Aplicar um modelo **copia** atributos, valores e categorias para a empresa, que depois edita à vontade. Aplicar de novo só acrescenta o que falta. *Vestuário* traz Tamanho (PP–XGG), Numeração (34–48), Cor (com amostra) e categorias básicas.
5. **Categorias** são uma lista simples por empresa (sem hierarquia no MVP).
6. **Código do produto** é um número sequencial por empresa (1, 2, 3…), fácil de falar no balcão. O **SKU** de cada variante é gerado pelo backend a partir dele (`12-P-AZUL`) quando não informado. SKU e código de barras são únicos por empresa (spec 04, regra 9).
7. **Preço base de venda e custo ficam na variante**, em `NUMERIC(12,2)`, moeda BRL. Tabelas de atacado e varejo são da PRI-001 e partem desse preço.
8. **Nada é apagado.** Produto e variante saem de venda com `status: inativo` (estoque, pedidos e histórico vão apontar para eles). Valor de atributo só pode ser apagado se nenhuma variante o usa.

### Permissões (acrescentadas ao catálogo do ADR-0017)
| Permissão | dono | administrador | equipe |
|---|:-:|:-:|:-:|
| `catalogo.ver` | ✓ | ✓ | ✓ |
| `catalogo.editar` | ✓ | ✓ | |
| `custos.ver` | ✓ | ✓ | |

Sem `custos.ver`, a API devolve `cost: null`. A decisão é do responsável (11/12/2026): a equipe consulta o catálogo, mas não cadastra, não muda preço e não vê o custo.

### API
- Dinheiro trafega como **string decimal** (`"59.90"`), nunca número de ponto flutuante (spec 06).
- Listas grandes (`GET /products`) usam **cursor opaco** e `limit` até 100.
- Erros de negócio com código estável: `sku_em_uso`, `codigo_barras_em_uso`, `valor_em_uso`, `grade_invalida`, `grade_grande_demais` etc.
- Código de barras informado precisa ser EAN-8, EAN-13 ou GTIN-14 com dígito verificador válido. Código interno para peça sem EAN é a CAT-002.

### Auditoria (AUD-001)
Produto criado e alterado, variante criada e alterada (preço, custo, SKU, código de barras, situação) entram em `audit_log` com antes e depois. Atributos e categorias não são auditados: não mexem com dinheiro nem estoque.

## Alternativas consideradas
- **Atributos fixos por segmento (colunas `tamanho`, `cor`).** Simples para vestuário, mas exige migração a cada segmento novo; contraria o ADR-0012.
- **Atributos em JSON livre na variante.** Sem integridade (dois "Azul" diferentes), sem ordem de grade e sem filtro confiável na loja.
- **Modelos de segmento como dados compartilhados entre empresas.** Uma edição de uma empresa afetaria as outras; copiar é mais seguro e mantém o isolamento por RLS.

## Consequências
- Estoque (INV-001), preço (PRI-001), pedido e etiqueta referenciam `product_variants.id`.
- Trocar os atributos de um produto existente fica para depois; até lá, o lojista inativa o produto e cria outro.
- Busca por texto começa com `ILIKE` em nome, SKU e código de barras; índice de trigramas entra quando houver volume medido (spec 05).
