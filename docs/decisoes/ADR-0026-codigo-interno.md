# ADR-0026 — Código interno para peça sem código de barras (CAT-002)

Data: 13/12/2026 · Situação: aceita · Faixa A

## Contexto
Muita peça de MEI (confecção própria, bazar, feira) não tem EAN. Sem um código, não dá para etiquetar, ler no PDV nem
conferir na expedição pela câmera. A especificação de expedição (`19_EXPEDICAO_SPEC.md`, seção 4) pede um código
**gerado por empresa, único, estável e nunca reaproveitado**. O ADR-0018 deixou isso para a CAT-002.

## Decisão
1. **Toda variante recebe um código interno** ao ser criada, tenha ou não código de barras do fabricante. Assim o
   código nunca muda, mesmo que a loja cadastre o EAN depois. As variantes que já existem recebem o código na migração.
2. **Formato: EAN-13 começando com `20`** (faixa de circulação restrita do GS1, reservada para uso dentro da loja):
   `20` + sequência de 10 dígitos + dígito verificador. Exemplo: `2000000000015`. Qualquer leitor e qualquer
   impressora de etiqueta trabalham com EAN-13 sem configuração.
3. **Sequência por empresa**, guardada num contador próprio que só cresce. Apagar ou desativar uma variante não
   devolve o número. O app não pode apagar o contador.
4. **Sem confusão entre códigos:** dentro da empresa, um código de barras informado não pode repetir o código
   interno de outra variante (409 `codigo_barras_em_uso`), e a geração pula números que já existam como código de
   barras. Empresas diferentes podem ter o mesmo número; cada uma só lê o próprio catálogo (RLS).
5. **Leitura:** `GET /catalog/codes/{code}` acha a variante pelo código de barras ou pelo código interno e diz qual
   bateu. Acha também itens inativos: PDV e expedição decidem se podem vender. A busca de produtos (`q`) também
   procura no código interno.
6. O código interno não é alterável pela API.

## Consequências
- Etiqueta de produto (faixa B) imprime o código de barras do fabricante quando houver e, se não houver, o interno.
- Coluna nova obrigatória em `product_variants`, preenchida na migração para as variantes existentes (só acrescenta
  dado; nada existente muda).
- Limite de 10 bilhões de códigos por empresa.

## Alternativas descartadas
- **Código só para quem não tem EAN:** o código mudaria de situação ao cadastrar o EAN, e etiquetas já impressas
  deixariam de valer.
- **Code 128 com prefixo da loja:** nem todo leitor barato lê bem, e o EAN-13 já cobre o caso.
- **Usar o SKU como código:** o SKU é editável pela loja, então não é estável.
