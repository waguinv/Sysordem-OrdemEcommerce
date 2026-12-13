# ADR-0031: Expedição, parte 2: romaneio de despacho e código de retirada

- **Status:** proposto (FUL-001, parte B)
- **Data:** 13/12/2026
- **Relacionados:** ADR-0030 (parte A), `19_EXPEDICAO_SPEC.md`, ADR-0022 (pedidos)

## Contexto

A parte A (ADR-0030) leva o pedido até `embalado`, com volumes numerados. Falta o último passo da expedição:

- **Entrega:** os volumes saem com uma transportadora ou um entregador. Sem conferir volume por volume na saída, um
  pedido de 3 volumes pode sair com 2.
- **Retirada:** o cliente busca no balcão. É preciso achar o pedido certo rápido e registrar que foi entregue a quem
  tinha o comprovante.

Etiqueta de transporte e rastreio dependem do adaptador de frete (SHP-001); o aviso ao cliente depende do n8n/WhatsApp.
Os dois ficam fora daqui.

## Decisões

### 1. Código do volume
- Cada volume tem o código `<número do pedido>-<volume>` (ex.: `1042-2`). Não precisa de tabela nova: o número do
  pedido é único na empresa e o volume é numerado na parte A. É o conteúdo da etiqueta interna do volume (Code 128,
  FUL-003).
- A tarefa passa a mostrar o código de cada volume (`packages[].code`).

### 2. Romaneio (entrega)
- O romaneio é a lista do que sai com **uma** transportadora ou entregador: `POST /fulfillment/manifests` com o nome
  (ex.: "Motoboy João", "Correios agência centro").
- Ler o código do volume (`POST /fulfillment/manifests/{id}/scans`) coloca o volume, e o pedido dele, no romaneio.
  Recusas (409):
  - `volume_nao_encontrado`: o código não é de nenhum volume desta empresa;
  - `pedido_de_retirada`: pedido de retirada não sai em romaneio;
  - `pedido_nao_embalado`: o pedido não está `embalado` (ainda na separação, já despachado ou cancelado);
  - `volume_em_outro_romaneio`: o volume já está em outro romaneio aberto ou já saiu.
  Ler de novo o mesmo volume no mesmo romaneio não muda nada (200).
- Tirar um pedido do romaneio aberto: `DELETE /fulfillment/manifests/{id}/orders/{order_id}`.
- **Confirmar a saída** (`POST /fulfillment/manifests/{id}/dispatch`, com o nome de quem recebeu, opcional):
  - exige ao menos um pedido (`romaneio_vazio`) e **todos os volumes** de cada pedido lidos (`volumes_faltando`,
    com a lista);
  - leva cada pedido de `embalado` para `despachado`, e a tarefa para `despachado`, numa transação só.
- Cancelar o romaneio aberto (`/cancel`, com motivo) solta os volumes para outro romaneio. Romaneio despachado não
  cancela.
- `despachado → entregue` continua pelo avanço manual do pedido (confirmação do entregador). Assinatura e foto de
  entrega ficam para quando houver envio de imagens na expedição.

### 3. Código de retirada
- Fechar os volumes de um pedido de **retirada** gera um código de 6 dígitos, único entre as retiradas pendentes da
  empresa. Ele aparece na tarefa (`pickup_code`) para a loja enviar ao cliente (WhatsApp ou e-mail; o envio
  automático vem com o n8n).
- No balcão, ler ou digitar o código (`POST /fulfillment/pickups`) acha o pedido e o entrega: pedido `entregue`,
  tarefa `retirado`, com quem entregou e quando. Código que não existe ou já foi usado: 404 `codigo_nao_encontrado`;
  cada tentativa errada fica na auditoria.
- **Não é senha**: serve para achar o pedido certo e registrar a entrega a quem tinha o comprovante. Por isso fica
  legível para a equipe da loja (que pode reenviar ao cliente que perdeu a mensagem). Vale uma vez, só para aquele
  pedido e só por quem está logado na loja.

### 4. Fila e estados
- Novos estados da tarefa: `despachado` (saiu no romaneio) e `retirado` (cliente buscou).
- Nova etapa na fila: `despachar` (tarefas `embalado`: entregas esperando romaneio e retiradas esperando o cliente).
  A fila sem filtro continua só com as tarefas em andamento (separar, conferir, decidir).

### 5. Relação com o avanço manual e o cancelamento
- Com a tarefa `embalado`, o avanço manual do pedido para `despachado` ou `entregue` responde 409 `use_a_expedicao`:
  o caminho é o romaneio ou o código de retirada. Pedidos sem tarefa (confirmados antes da expedição) seguem à mão.
- Cancelar um pedido `embalado` cancela a tarefa, tira o pedido de romaneio aberto e invalida o código de retirada.

### 6. Permissões
Tudo com `pedidos.expedir` (todos os papéis): romaneio, leitura dos volumes, saída, cancelamento do romaneio e
entrega por código.

## Consequências
- Migração 0017: tabelas `fulfillment_manifests` e `fulfillment_manifest_packages` (com `tenant_id` e RLS);
  `fulfillment_tasks` ganha o código de retirada, quem e quando retirou, e os estados novos. Só cria e acrescenta:
  nenhum dado existente muda.
- Um volume só pode estar em um romaneio ativo (índice único parcial); um código de retirada só pode estar em uma
  tarefa `embalado` da empresa (índice único parcial).
- Indicador de tempo pedido → despacho fica possível com `dispatched_at`.
