# ADR-0021 — Clientes e fornecedores: cadastro mínimo, dado pessoal por papel e anonimização

**Status:** proposta (12/12/2026) · **Faixa:** A · **Relacionadas:** ADR-0016, ADR-0017, ADR-0020, specs 02, 04, 06, 07, 11, 19 · **Tarefa:** CUS-001

## Contexto
Os pedidos (ORD-001), a loja e a expedição precisam de um cliente com contato e endereço de entrega. Compras precisam de fornecedor. A spec 07 pede acesso a dados pessoais restrito por papel e o registro de consentimentos. A spec 11 (LGPD) pede minimização, exportação e exclusão ou anonimização. O ADR-0020 deixou o vínculo entre cliente e lista de preço para esta tarefa.

## Decisão
O responsável decidiu (12/12/2026): **a equipe cadastra clientes, mas vê o CPF mascarado**, e **a anonimização entra agora, só para o dono**.

### Modelo
1. **Cliente e fornecedor ficam em tabelas separadas** (`customers`, `suppliers`), com a mesma validação de documento. Têm permissões e tratamento de dado pessoal diferentes. Uma empresa que é cliente e fornecedora ao mesmo tempo é rara em MEI e fica com dois cadastros.
2. **Cadastro mínimo:** só o nome é obrigatório. No balcão, nome e WhatsApp bastam. Ficam fora a data de nascimento e qualquer dado sensível, que não são necessários (minimização).
3. **Tipo de pessoa** (`pf`/`pj`) é fixo depois do cadastro: ele decide se o documento é CPF ou CNPJ.
4. **Documento** é opcional, validado pelo dígito verificador e **único por empresa** quando informado (índice parcial). Aceita o **CNPJ alfanumérico** (IN RFB 2.229/2024, inscrições a partir de julho de 2026): 12 posições com letras ou dígitos mais 2 dígitos verificadores, com cada caractere valendo seu código ASCII menos 48. O documento é guardado sem pontuação. A inscrição estadual fica para o módulo fiscal.
5. **Telefone** é guardado só com dígitos e DDD, mais a marcação "é WhatsApp". **Endereços** do cliente: até 5, com um principal; o CEP é validado só no formato. A consulta de CEP por API externa fica para a tela (faixa B) ou para depois.
6. **Consentimento de marketing:** `accepts_marketing` mais a data da última mudança. Desmarcar vale na hora. Mensagens transacionais (pedido, entrega) não dependem dele.
7. **Lista de preço do cliente:** `price_list_id` aponta para uma lista personalizada ativa (ADR-0020). O cálculo de preço aceita `customer_id` e usa a lista do cliente se ela ainda estiver ativa; se ela tiver sido desligada, o cálculo cai no atacado ou no varejo, sem erro. `price_list_id` e `customer_id` não vão juntos.
8. **Nada se apaga.** Cliente e fornecedor saem de uso com `inativo`.

### Dado pessoal por papel
| Permissão | dono | administrador | equipe |
|---|:-:|:-:|:-:|
| `clientes.ver` | ✓ | ✓ | ✓ |
| `clientes.editar` | ✓ | ✓ | ✓ |
| `clientes.documento` (CPF inteiro; trocar documento já cadastrado) | ✓ | ✓ | |
| `clientes.anonimizar` | ✓ | | |
| `fornecedores.ver` | ✓ | ✓ | |
| `fornecedores.editar` | ✓ | ✓ | |

- Sem `clientes.documento`, o CPF sai mascarado (`***.456.789-**`). O **CNPJ sai inteiro**, porque é dado público da empresa.
- A equipe vê nome, telefone, e-mail e endereço: precisa deles para vender e entregar.
- A equipe pode informar o documento de um cliente que ainda não tem. Trocar ou apagar um documento já cadastrado exige `clientes.documento`.
- A busca por documento completo acha o cadastro exato para todos, com o resultado mascarado. Assim o balcão encontra o cliente pelo CPF sem ver o CPF de outros.
- **Auditoria sem dado pessoal:** a trilha registra quais campos mudaram (`campos: ["phone", "addresses"]`), nunca os valores. A trilha é append-only e não seria alcançada pela anonimização (spec 11; regra 11 do `CLAUDE.md`).

### Anonimização (pedido do titular)
- `POST /customers/{id}/anonymize`, só para o dono, com motivo obrigatório. **É irreversível.**
- Troca o nome por "Cliente anonimizado" e apaga nome fantasia, documento, e-mail, telefone, observações e endereços. Também retira o consentimento e a lista, inativa o cadastro e registra a data.
- O `id` continua, para os pedidos antigos apontarem para ele. Os pedidos guardam cópias do cliente e do endereço (spec 04). **Se essas cópias também devem ser anonimizadas, e quando, depende dos prazos de guarda fiscal e contábil.**

### Dúvidas para validação jurídica (não decididas aqui)
- Prazo de guarda dos dados do cliente ligados a vendas e documentos fiscais, e se a cópia no pedido pode ou deve ser anonimizada antes do fim desse prazo.
- Base legal para guardar telefone e endereço de quem compra no balcão sem cadastro completo (execução de contrato *vs.* legítimo interesse).
- Texto do consentimento de marketing e onde ele é exibido na loja.

### Rotas
| Rota | Permissão |
|---|---|
| `GET /customers`, `GET /customers/{id}` | `clientes.ver` |
| `POST /customers`, `PATCH /customers/{id}` | `clientes.editar` |
| `POST /customers/{id}/anonymize` | `clientes.anonimizar` |
| `GET /suppliers`, `GET /suppliers/{id}` | `fornecedores.ver` |
| `POST /suppliers`, `PATCH /suppliers/{id}` | `fornecedores.editar` |
| `POST /pricing/quote` com `customer_id` | `catalogo.ver` |

## Consequências
- O pedido (ORD-001) recebe `customer_id`, copia nome e endereço como snapshot e calcula o preço com a lista do cliente.
- A exportação dos dados do titular (portabilidade, spec 02 §12) fica para uma tarefa à parte, junto com a exportação geral da empresa.
- A importação de clientes por CSV (P1) reaproveita a mesma validação.
