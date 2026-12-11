# 19 — Expedição: separação, conferência, etiquetas e despacho pelo celular

> Complementa `07_MODULE_SPECIFICATIONS.md` §Expedição e `02_PRD_REQUIREMENTS.md` §8. Protótipo navegável: [`prototipo/expedicao.html`](../../prototipo/expedicao.html).

## 1. Como o mercado faz hoje (pesquisa, dez/2026)
Fontes de fornecedores de software de expedição (ShipStation, Shopify, NetSuite, Red Stag, EasyPost etc.) convergem num fluxo único para pequenas operações:

1. **Lista de separação** (pick list) com **foto do produto** e **ordenada pelo caminho físico** no estoque.
2. **Separação por pedido** quando o volume é baixo; **separação em lote** (*batch picking*) quando há muitos pedidos pequenos com itens repetidos, usando uma sacola/caixa numerada por pedido.
3. **Leitura (bipe) de cada item na separação** — no lote, bipa-se o item **e** a sacola do pedido.
4. **Segunda leitura na embalagem**, antes de fechar a caixa (conferência).
5. Etiqueta, despacho e aviso de rastreio.

Esses fornecedores dizem que a leitura em vez da conferência visual reduz muito os erros de envio. Os percentuais citados são marketing e não foram verificados; o princípio de "bipar duas vezes" é consenso.

## 2. Fluxo no sistema

```
Pedido pago/confirmado ──► reserva já existente vira TAREFA DE SEPARAÇÃO (automática)
        │
        ▼
 [SEPARAR] celular: lista por localização → bipa item → confirma qtd → (falta? registra divergência)
        │
        ▼
 [CONFERIR] celular/bancada: bipa pedido/sacola → bipa cada item → escolhe embalagem → peso → volumes
        │
        ▼
 [ETIQUETAR] etiqueta de volume (interna) + etiqueta de transporte (adaptador) ou comprovante de retirada
        │
        ▼
 [DESPACHAR] bipa cada volume no romaneio da transportadora/entregador → coleta confirmada
        │                                     └─► Retirada: cliente mostra código → bipa → entregue
        ▼
 Evento ShipmentDispatched → n8n envia rastreio ao cliente (WhatsApp/e-mail)
```

### Regras
- **Geração automática:** `OrderConfirmed` (pagamento confirmado por webhook, ou confirmação manual para "combinar no WhatsApp") cria `PickTask` na mesma transação via outbox. Idempotente por `order_id`.
- **Prioridade da fila:** retirada hoje > entrega no mesmo dia > prazo de postagem mais curto > ordem de pagamento.
- **Agrupamento em lote (opcional por loja):** pedidos de 1–2 itens podem ser agrupados em uma *onda* (até N pedidos, configurável); cada pedido recebe uma sacola numerada.
- **Leitura obrigatória** (configurável por loja: obrigatória / recomendada). Item errado → bloqueia, vibra e toca som de erro. Quantidade > 1 → pode bipar N vezes ou bipar 1 e digitar quantidade (configurável; o padrão é bipar cada peça).
- **Falta/avaria na separação:** registra divergência com motivo (sem saldo físico, avariado, não encontrado). O pedido vai para **"Aguardando decisão"**: substituir variante (com aceite do cliente), retirar item (estorno parcial pelo PSP) ou aguardar reposição. Gera **ajuste de estoque auditado** (ledger) quando confirmado pelo gestor.
- **Conferência:** só libera "Fechar volume" com 100% dos itens lidos. Divergência na conferência devolve à separação.
- **Volumes:** um pedido pode ter vários volumes; cada volume tem etiqueta própria ("Vol. 1/2").
- **Auditoria:** quem separou, quem conferiu, horários, leituras erradas e divergências (`AuditLog`). Foto opcional do volume fechado como evidência.

### Estados
- `PickTask`: `pending → in_progress → picked | short_picked → cancelled`
- `PackTask`: `pending → verifying → packed | returned_to_pick`
- `Shipment`: `label_pending → labeled → ready → dispatched → delivered | returned`
- Pedido (de `04_DOMAIN_MODEL`): `confirmed → picking → packed → dispatched → delivered`

### Entidades novas
`StockLocation` (ex.: "Arara 3 · Prateleira B", opcional), `PickWave`, `PickTask`, `PickTaskItem`, `PickScan`, `PickDiscrepancy`, `PackTask`, `Package` (volume: dimensões, peso, embalagem), `Shipment`, `ShippingLabel`, `DispatchManifest` (romaneio), `PickupCode`. Todas com `tenant_id` e RLS.

## 3. Leitura de códigos pelo celular
Três formas, todas tratadas pela mesma função de "leitura":

| Forma | Como | Observação |
|---|---|---|
| **Câmera do celular** | API nativa `BarcodeDetector` quando existir; **biblioteca WebAssembly (família ZXing)** nos demais | `BarcodeDetector` funciona no Chrome para Android, mas **não no Safari/iPhone** (desativado por padrão) nem no Firefox (fonte: MDN/caniuse). Por isso a produção usa a biblioteca em todos os aparelhos e a API nativa como aceleração |
| **Leitor Bluetooth/USB** | Leitor funciona como teclado: digita o código + Enter | Mais rápido para quem separa muitos pedidos; barato |
| **Digitação** | Campo com teclado numérico | Fallback quando a etiqueta está danificada |

Feedback obrigatório: som + vibração + cor (verde/vermelho) + texto — nunca só cor.

## 4. Etiquetas

| Etiqueta | Conteúdo | Formato de impressão |
|---|---|---|
| **Produto / tag de roupa** | Nome curto, variante (tam./cor), preço opcional, **Code 128** com SKU ou EAN | Folha A4 (várias por folha) ou térmica 40×25 mm / 50×30 mm |
| **Localização** | Código da localização (Code 128) | A4 |
| **Volume / pedido** (interna) | Nº pedido, volume x/y, destinatário (nome + cidade), modalidade, Code 128 do volume | Térmica **100×150 mm** ou A4 |
| **Transporte** | Gerada pelo **adaptador da transportadora** (não inventamos layout de transportadora) | PDF/ZPL devolvido pela API |
| **Comprovante de retirada** | Código curto + QR para o cliente apresentar | Tela do celular do cliente / WhatsApp |

- Impressão pelo navegador (PDF com `@page` no tamanho certo) funciona com qualquer impressora no MVP. **ZPL** (linguagem de impressoras térmicas compatíveis com Zebra) fica para depois.
- **Código interno para peça sem EAN:** gerado por tenant, único, estável (ex.: prefixo da loja + sequência); nunca reutilizado.

### Adaptador de transporte `ShippingProvider`
`quote(cep_origem, cep_destino, volumes)` · `buy_label(shipment)` · `get_label_pdf(id)` · `cancel_label(id)` · `track(code)` · `parse_webhook`.

| Provedor | Situação encontrada | Prioridade |
|---|---|---|
| **Melhor Envio** | API gratuita, com **sandbox**; cobre cotação, compra, geração, impressão e cancelamento de etiquetas (fontes: blog oficial e integrações de terceiros). Etiqueta precisa ser postada no prazo (citado: até 7 dias para Correios) | **1º** — atende quem não tem contrato |
| **Correios (contrato)** | API de Pré-Postagem exige **contrato**; chave gerada no **CWS** (homologação e produção separadas); API de Pré-Postagem identificada como código 36 no catálogo do CWS | 2º — para lojas com contrato |
| **Entrega própria / motoboy** | Etiqueta de volume interna + romaneio com assinatura/foto | MVP |
| **Retirada na loja/feira** | Código de retirada | MVP |

**[verificar]** endpoints, autenticação e formatos na documentação oficial de cada provedor (a do Correios exige login no CWS) e testar no sandbox antes de declarar pronto — regra do `CLAUDE.md`.

## 5. Telas (celular)
1. **Fila** — cartões por pedido: prazo, modalidade, nº de itens, quem está separando. Filtros: Separar · Conferir · Despachar.
2. **Separação** — item atual em destaque (foto grande, localização, tamanho/cor, quantidade), barra de progresso, botão gigante "Ler código", "Não encontrei".
3. **Conferência** — lista de itens com ✓ por leitura, seleção de embalagem, peso, "Fechar volume e imprimir".
4. **Etiqueta** — prévia e impressão.
5. **Despacho** — romaneio por transportadora, leitura dos volumes, "Confirmar coleta".

Acessibilidade: alvos ≥ 48 px, alto contraste, funciona com uma mão, textos curtos, sem depender de cor.

## 6. Indicadores (dashboard)
Pedidos aguardando separação, tempo médio pedido→despacho, acurácia de separação (leituras erradas ÷ total), divergências por motivo, pedidos atrasados.

## 7. Testes obrigatórios
1. Pedido pago gera **uma** tarefa (reenvio de webhook não duplica).
2. Leitura de item de outro pedido é bloqueada.
3. Tenant A não vê tarefas/etiquetas do tenant B.
4. Falta na separação não altera saldo sem aprovação; ajuste aprovado gera movimento no ledger.
5. Conferência incompleta não permite fechar volume.
6. Cancelamento do pedido durante a separação cancela a tarefa e libera a reserva.
7. Duas pessoas não separam a mesma tarefa ao mesmo tempo (lock otimista).
8. Etiqueta de transporte cancelada não fica associada ao volume.
