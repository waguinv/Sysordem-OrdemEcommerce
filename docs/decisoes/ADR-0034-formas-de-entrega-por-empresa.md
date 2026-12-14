# ADR-0034: Formas de entrega escolhidas por cada empresa

- **Status:** proposto (SHP-002)
- **Data:** 14/12/2026
- **Relacionados:** `19_EXPEDICAO_SPEC.md` §4 (provedores), ADR-0032 (Melhor Envio: conexão e cotação),
  ADR-0031 (retirada com código), regras 4, 5 e 10 do `CLAUDE.md`

## Contexto

Cada loja entrega de um jeito: umas só fazem retirada na loja ou na feira, outras têm motoboy no bairro, outras
mandam pelos Correios ou por transportadora. Até aqui a plataforma sabia **cotar** frete pelo Melhor Envio
(ADR-0032), mas não sabia **o que cada loja oferece** ao cliente. O pedido só guarda `retirada` ou `entrega`, e o
frete é um valor combinado à mão.

O dono pediu que a plataforma fique pronta para cada empresa escolher as próprias formas de entrega e a própria
integração. A loja virtual é a mesma para todos (regra 4): o que muda é a configuração de cada empresa, nunca o código.

## Decisões

### 1. Três tipos de entrega, ligados ou desligados por empresa
| Tipo | O que é | Preço |
|---|---|---|
| `retirada` | Cliente busca na loja ou na feira (código de retirada, ADR-0031) | Grátis |
| `entrega_propria` | Entrega da própria loja (motoboy, carro) por **faixas de CEP** | Taxa da faixa |
| `transportadora` | Serviços do provedor que a loja conectou (hoje o Melhor Envio) | Cotação + acréscimo da loja |

- Configuração em `GET/PUT /delivery-settings`: ver com `empresa.ver`, mudar com `empresa.editar`. O `PUT` troca a
  configuração inteira (a tela sempre envia o formulário todo).
- Empresa nova começa com tudo desligado: nada aparece no checkout até o lojista escolher.
- **Retirada:** instruções (endereço, horário; até 300 caracteres) e prazo para ficar pronta (0 a 30 dias).
- **Entrega própria:** faixas de CEP em `/delivery-zones` (nome, CEP inicial e final, taxa, prazo mínimo e máximo),
  até 100 por empresa. Faixas **não podem se sobrepor** (409 `faixa_sobreposta`): um CEP cai em no máximo uma faixa,
  sem regra de desempate. Faixa por CEP em vez de bairro porque o nome do bairro varia na escrita e o CEP não.
- **Transportadora:** o lojista escolhe quais serviços mostrar (`services`, os ids do provedor; lista vazia = todos),
  um acréscimo fixo (embalagem) e dias a mais de manuseio. A lista de serviços vem do provedor conectado em
  `GET /delivery-settings/carrier-services` (Melhor Envio: `GET /api/v2/me/shipment/services`, só leitura).
- **Pacote padrão:** peso e medidas usados quando ainda não há volumes medidos (checkout, balcão). O produto ainda
  não tem peso e medidas no cadastro (ADR-0032 §5); o pacote padrão é a forma simples e comum de cotar antes disso.

### 2. Frete grátis
- Valor mínimo do pedido (`min_amount`) e a quais tipos se aplica (`entrega_propria`, `transportadora`).
- Na entrega própria, a taxa da faixa vira zero. Na transportadora, **só a opção mais barata** vira zero (a loja
  paga a etiqueta; oferecer todas grátis seria dar SEDEX de graça). As outras continuam com preço.
- A opção mostra o preço original (`original_price`) para a tela poder mostrar "~~R$ 18,90~~ Grátis".

### 3. Calcular as opções: `POST /delivery-options`
- Entrada: CEP de destino (opcional: sem CEP, só a retirada), subtotal e volumes (opcional: sem volumes, usa o pacote
  padrão). Exige `pedidos.criar`.
- Saída: a lista pronta para mostrar, com `id` estável (`retirada`, `zona:<uuid>`, `<provedor>:<serviço>`), tipo,
  nome, preço, prazo e se é grátis. Retirada primeiro; depois do mais barato.
- **Uma integração com problema não derruba as outras:** se o provedor estiver fora do ar, a conexão vencida ou faltar
  CEP de origem ou pacote, as opções da transportadora somem e `carrier_status` diz o motivo, para o painel mostrar o
  caminho ("Conecte o serviço de frete", "Informe o CEP de origem"). Retirada e entrega própria continuam.
- O cálculo é **do servidor** (regra 10). Quando o checkout da loja virtual existir, ele vai recalcular a opção
  escolhida pelo `id` no servidor ao criar o pedido, com o subtotal do próprio carrinho, nunca com o preço que veio da
  tela. Essa ligação com o pedido fica para a tarefa do checkout.

### 4. Novos provedores
- Cada provedor novo (Correios com contrato, outro agregador) entra como mais um adaptador de `ShippingProvider`,
  com `services()` e `quote()`. A configuração da loja não muda: os serviços aparecem na mesma lista.
- Uma conta de frete por empresa, como hoje (ADR-0032). Mais de uma conta ao mesmo tempo fica para quando houver o
  segundo provedor.

## Consequências
- Migração 0019: tabelas `delivery_settings` e `delivery_zones`, com `tenant_id` e RLS. Só cria.
- Auditoria: `entrega.configuracao_alterada`, `entrega.faixa_criada`, `entrega.faixa_alterada`,
  `entrega.faixa_removida`.
- A cotação livre e a do pedido (ADR-0032) continuam iguais: são ferramentas da expedição, sem filtro nem frete
  grátis.
- **[verificar no sandbox]** a lista de serviços do Melhor Envio com a conta conectada.
