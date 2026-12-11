# ADR-0017 — Papéis fixos com catálogo de permissões no código

**Status:** proposta (11/12/2026) · **Faixa:** A · **Relacionadas:** ADR-0016, specs 04, 06, 07, 11, 14 · **Tarefa:** TEN-002

## Contexto
O RLS (ADR-0016) isola empresas, mas não papéis: dentro da empresa ativa, qualquer vínculo passa nas políticas. A spec 11 pede RBAC com menor privilégio; a spec 14 exige teste de "usuário sem permissão não aplica desconto/cancela venda". A spec 04 lista `Role`, `Permission` e `UserRole` como entidades, o que sugere papéis configuráveis por empresa.

O público do MVP é MEI e pequena loja: 1 a 5 pessoas. Papéis configuráveis exigem tela de edição, regras para não travar a empresa e testes por combinação. O ganho só aparece com equipes maiores.

## Decisão
1. **Três papéis fixos**, já gravados em `tenant_memberships.role` desde o TEN-001: `dono`, `administrador` e `equipe`. Nenhuma migração nova.
2. **Permissões são ações nomeadas `<recurso>.<ação>`** (ex.: `membros.gerenciar`), declaradas num catálogo no código (`sysordem_api/tenants/permissions.py`). O mapa papel → permissões também fica no código, versionado e revisado em PR.
3. **O backend decide.** Cada rota declara a permissão de que precisa (`require_permission(...)`), conferida depois do vínculo e do contexto do RLS. Sem a permissão: **403 `sem_permissao`**. O frontend usa `GET /api/v1/me/permissions` só para mostrar ou esconder botões; nunca é autoridade (regra 10 do `CLAUDE.md`).
4. **Cada módulo acrescenta as próprias permissões** no PR em que cria as rotas (ex.: `vendas.desconto` no módulo de vendas), com teste negativo para o papel que não a tem.
5. **Regras que não cabem em "tem ou não tem a permissão"** ficam no serviço, com teste:
   - Só `dono` concede, altera ou retira o papel `dono`.
   - A empresa nunca fica sem dono: rebaixar ou remover o último dono responde **409 `ultimo_dono`**. As alterações de vínculos de uma empresa travam a linha da empresa (`SELECT ... FOR UPDATE`), para duas mudanças simultâneas não removerem os dois últimos donos.
   - Qualquer pessoa pode sair da empresa (remover o próprio vínculo), menos o último dono.

### Permissões iniciais

| Permissão | dono | administrador | equipe |
|---|:-:|:-:|:-:|
| `empresa.ver` | ✓ | ✓ | ✓ |
| `empresa.editar` | ✓ | ✓ | |
| `membros.ver` | ✓ | ✓ | |
| `membros.gerenciar` | ✓ | ✓ | |

`equipe` não vê a lista de membros porque ela traz e-mails (LGPD: menor exposição de dado pessoal).

## Alternativas consideradas
- **Papéis configuráveis por empresa (tabelas `roles`, `permissions`, `role_permissions`).** Fica para quando houver demanda (filiais, equipes maiores). A migração é direta: os três papéis fixos viram papéis-padrão de cada empresa, e o catálogo de permissões continua o mesmo.
- **Checar o papel direto nas rotas (`if role == "dono"`).** Espalha a regra e dificulta criar papéis depois; descartada.

## Consequências
- Mudar o que um papel pode fazer exige PR e deploy; não há tela de papéis no MVP.
- Mudanças de papel e remoções de membro precisam entrar no audit log quando o AUD-001 existir.
- Convite de novos membros fica no FND-004; até lá, vínculos novos só nascem ao criar empresa.
