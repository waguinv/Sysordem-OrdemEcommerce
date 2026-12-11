# ADR-0015 — Login por sessão em cookie e ligação web ↔ API pela mesma origem

**Status:** proposta (11/12/2026) · **Faixas:** A e B · **Relacionadas:** ADR-0006, specs 03 §8, 06, 11

## Contexto
A spec pede "OAuth2/OIDC ou autenticação de sessão segura; tokens curtos e refresh protegido" (03 §8), senhas com Argon2id, sessões revogáveis com expiração, cookies Secure/HttpOnly/SameSite e proteção contra CSRF e força bruta (11). O frontend é um app TypeScript com renderização no servidor que serve loja e painel (ADR-0006). A revisão cruzada do FND-001 pediu decidir, antes do login, como o navegador fala com a API.

## Decisão
1. **Mesma origem.** O navegador só fala com o app web. O web repassa `/api/*` para a API pela rede interna (`http://api:8000`), e a renderização no servidor chama a API pelo mesmo endereço interno. **Sem CORS no MVP.** Se um dia houver origem separada (ex.: app nativo), entra CORS com lista de origens por ambiente, em nova ADR.
2. **Sessão opaca no servidor, não JWT.** Ao entrar, a API gera um token aleatório de 256 bits e guarda só o **hash SHA-256** na tabela `user_sessions`. O token vai num cookie `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`. Motivo: revogação imediata (sair, trocar senha, bloquear usuário) sem lista negra de JWT, e nada sensível legível no navegador.
3. **Expiração:** ociosidade de 12 h (renovada a cada uso) e limite absoluto de 30 dias. `POST /api/v1/auth/refresh` **troca** o token (o antigo é revogado), o que atende ao "refresh protegido" da spec e reduz o risco de sessão roubada.
4. **CSRF:** além de `SameSite=Lax`, todo método que altera dados com sessão por cookie exige o cabeçalho `X-Requested-With: sysordem`. Navegadores não enviam cabeçalho próprio para outra origem sem CORS, e a API não libera CORS.
5. **Senhas:** Argon2id (biblioteca `pwdlib`), com rehash automático quando os parâmetros mudarem.
6. **Força bruta:** limite no Redis por e-mail e por IP; acima dele a API responde 429. A mensagem de erro é sempre a mesma ("e-mail ou senha inválidos") e o tempo de resposta não revela se o e-mail existe.
7. **Erros** sempre no envelope `{code, message, details, request_id}` (spec 06), com `request_id` também no cabeçalho `X-Request-ID` e nos logs.
8. **Contrato:** a API (FastAPI) gera o OpenAPI; o arquivo `packages/api-contract/openapi.json` é versionado e a CI falha se ele divergir do código. A faixa B gera o cliente TypeScript a partir desse arquivo. Os `operationId` seguem `<tag>_<função>`.

## Fora desta decisão (próximas tarefas)
- Vínculo usuário ↔ empresa e escolha da empresa ativa: TEN-001.
- MFA para superadmin e ações sensíveis: nova tarefa FND-003.
- Convite e recuperação de acesso por e-mail: nova tarefa FND-004 (depende de provedor de e-mail).
- Login de consumidor na loja: definido com o checkout (WEB-002).

## Consequências
- A faixa B precisa configurar o repasse de `/api/*` no app web e enviar `X-Requested-With` em toda chamada que altera dados.
- Em desenvolvimento local sem HTTPS, o cookie usa `Secure` desligado por configuração (`API_COOKIE_SECURE=false`); em staging e produção é obrigatório.
- Cada requisição autenticada faz uma consulta à tabela de sessões (índice pelo hash). Se pesar, cache curto no Redis.
