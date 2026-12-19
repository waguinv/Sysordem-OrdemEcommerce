# API de administração para a Central SysOrdem (`sysordem.product.admin/v1`)

A Central vende e cobra o Ordem+ E-commerce (ADR-0040). Por esta API ela vê as empresas, define plano e prazo de
acesso, dá tolerância, bloqueia, suspende e cria empresa para um contrato novo. A loja não fala com o Asaas e não
guarda dado de pagamento. É o mesmo contrato do Concursos e do Remote Support (`lib/product-admin.ts` da Central).

## Onde e como chamar
- **Base:** `http://127.0.0.1:<PORTA_API>/api/central/v1` (padrão 8021), chamada de dentro do servidor.
  - Pela internet não existe: o nginx da loja devolve 404 para `/api/central/`.
  - A API também recusa o que passou pelo nginx (cabeçalho `X-Forwarded-For` ou `X-Real-IP`).
- **Segredo:** `API_CENTRAL_ADMIN_SECRET` no `.env.producao` da loja, com o mesmo valor de `ECOMMERCE_ADMIN_SECRET`
  no `.env.local` da Central (32+, `openssl rand -hex 32`). Gerado e copiado no servidor, nunca por chat ou Git.
- **Cabeçalhos:**
  - `X-SysOrdem-Timestamp`: segundos Unix;
  - `X-SysOrdem-Nonce`: 16 a 64 caracteres `[A-Za-z0-9_-]`, de uso único;
  - `X-SysOrdem-Operator`: base64url de `{"usuario","nome","perfil"}`;
  - `X-SysOrdem-Signature`: `sha256=` + hex de HMAC-SHA256 sobre
    `<ts>.<nonce>.<MÉTODO> <caminho com ?consulta>.<operador>.<corpo>`.
- **Limites:** janela de 300 s; nonce repetido recebe 409; 240 chamadas por minuto; corpo de até 20 KB.
- **Erros:** `{"erro": "mensagem"}` — 400 dados, 401 assinatura, 403 perfil, 404 não encontrado, 409 conflito ou
  repetição, 429 limite de chamadas, 503 segredo não configurado.

## Perfis da Central (conferidos aqui)
| Ação | Perfis |
|---|---|
| ler (resumo, empresas, planos) | admin, finance, support, operations, commercial, viewer |
| criar empresa | admin, commercial, finance |
| acesso (prazo, tolerância, bloqueio) e planos | admin, finance |
| suspender ou reativar | admin |
| auditoria | admin |

## Rotas
| Método e caminho | Para quê |
|---|---|
| `GET /resumo` | Empresas por situação e por plano, empresas em teste. |
| `GET /empresas?busca=&situacao=ACTIVE\|GRACE\|BLOCKED\|SUSPENDED` | Lista de empresas. |
| `GET /empresas/{slug}` | Uma empresa. |
| `POST /empresas` | Contrato fechado de empresa que ainda não usa a loja: cria a empresa e convida o primeiro dono. |
| `POST /empresas/{slug}/acesso` | Plano, prazo, tolerância e bloqueio por cobrança. |
| `POST /empresas/{slug}/situacao` | Suspensão administrativa (fim de contrato, abuso, pedido do cliente). |
| `GET /planos`, `PUT /planos` | Limites e recursos por plano. O preço fica na Central. Plano nenhum é apagado. |
| `GET /auditoria?limite=` | Ações feitas pela Central, com o operador. |

### Empresa (resposta)
```json
{
  "slug": "atelie-silva", "nome": "Ateliê Silva", "status": "ACTIVE", "situacao_cobranca": "GRACE",
  "plano": {"codigo": "padrao", "nome": "Padrão"}, "em_teste": false, "contrato_ref": "CTR-2026-0042",
  "acesso_ate": "2027-01-09", "tolerancia_dias": 7, "tolerancia_ate": "2027-01-16",
  "bloqueada_pela_central": false,
  "uso": {"produtos": 120, "usuarios": 3, "pedidos_mes": 41, "ia_fotos_mes": 12},
  "limites": {"produtos": 500, "usuarios": 5, "pedidos_mes": null, "ia_fotos_mes": 300},
  "criada_em": "2026-12-09T20:00:00Z"
}
```
- **`situacao_cobranca`:** `ACTIVE` (sem prazo ou dentro dele), `GRACE` (venceu, na tolerância: tudo funciona, com
  aviso), `BLOCKED` (passou da tolerância, ou a Central bloqueou).
- **O que `BLOCKED` recusa no painel:** cadastrar produto, convidar ou adicionar membro, ligar integração
  (pagamentos, frete, automações). **Continua:** a loja virtual vendendo, pedidos e pagamentos, estoque, expedição,
  PDV, ver e exportar.
- **`status: SUSPENDED`:** ninguém da empresa entra no painel e a loja virtual sai do ar.
- **Nunca vem na resposta:** clientes finais, pedidos, produtos ou pagamentos; só contagens.

### `POST /empresas`
```json
{"nome": "Ateliê Silva", "slug": "atelie-silva", "plano": "padrao", "contrato_ref": "CTR-2026-0042",
 "acesso_ate": "2027-01-09", "tolerancia_dias": 7, "admin": {"nome": "Joana Silva", "email": "joana@atelie.com.br"}}
```
- **Resposta (201):** `{"empresa": {...}, "admin": {"email", "nova_conta", "senha_temporaria": null, "convite_url"}}`.
- O primeiro dono recebe **convite** (link de uso único, 7 dias), não senha. Mostre o `convite_url` **uma vez** ao
  operador para entregar por canal seguro; com e-mail configurado, o convite também vai por e-mail.
- E-mail que já tem conta: só ganha o vínculo de dono (`nova_conta: false`, `convite_url: null`).
- `slug` repetido: 409.
- Empresa que já usa a loja (veio do cadastro aberto): não crie outra; use `POST /empresas/{slug}/acesso` com
  `definir`/`somar` e o `plano` do contrato. Isso tira a empresa do teste.

### `POST /empresas/{slug}/acesso`
Todas as ações aceitam `motivo`, que vai para a auditoria.

| `acao` | Campos | Efeito |
|---|---|---|
| `definir` | `acesso_ate` (obrigatório), `plano`, `contrato_ref` | Prazo exato. Tira o bloqueio da Central e o teste. |
| `somar` | `meses` (1 a 36, padrão 1), `plano`, `contrato_ref` | Soma ao prazo atual ou, se já venceu, a hoje. Tira o bloqueio e o teste. É o "pagamento confirmado". |
| `tolerancia` | `dias` (0 a 60) | Dias de tolerância depois do vencimento. |
| `bloquear` | | Bloqueia já, mesmo dentro do prazo (ex.: estorno). |
| `sem-prazo` | `plano` | Sem vencimento (cortesia, piloto). Tira o bloqueio e o teste. |

### `POST /empresas/{slug}/situacao`
`{"status": "SUSPENDED" | "ACTIVE", "motivo": "..."}`. O motivo é obrigatório.

### `PUT /planos`
```json
{"planos": {"padrao": {"nome": "Padrão",
 "limites": {"produtos": 500, "usuarios": 5, "pedidos_mes": null, "ia_fotos_mes": 300},
 "recursos": ["pagamentos_online", "frete_integrado", "automacoes", "pdv", "atacado"]}}}
```
- `null` no limite significa sem limite; plano ausente da lista não muda; plano nenhum é apagado.
- Limites conhecidos: `produtos`, `usuarios`, `pedidos_mes` e `ia_fotos_mes` (fotos analisadas pela IA no mês,
  ADR-0041). **Limite ausente** num plano que já existe fica como estava (uma Central que ainda não conhece um
  limite novo não o apaga); num plano novo, fica sem limite.
- Recursos conhecidos: `pagamentos_online`, `frete_integrado`, `automacoes`, `pdv`, `atacado`. Chave desconhecida: 400.
- **O limite só recusa o que aumenta o uso.** Pedido da loja virtual nunca é recusado por limite.

## Ligação com o fluxo da Central (a fazer na Central)
1. Contrato assinado → empresa do cadastro aberto: `acesso: definir/somar` com o plano; empresa nova: `POST /empresas`.
2. Pagamento confirmado no Asaas → `acesso: somar` (ou `definir` com a data da próxima fatura).
3. Fatura vencida → nada: a tolerância corre sozinha. Para cortar antes, `bloquear`.
4. Cancelamento → `situacao: SUSPENDED`, depois de combinar a exportação dos dados com o cliente.
