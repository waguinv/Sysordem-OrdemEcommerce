# ADR-0039 — Verificação em duas etapas (código do aplicativo autenticador)

- **Situação:** aceita
- **Data:** 15/12/2026
- **Tarefa:** FND-003 (faixa A), depende da FND-002 (ADR-0015, login e sessão)
- **Especificação:** `11_SECURITY_LGPD.md` ("MFA para superadmin e ações sensíveis"), `03_ARCHITECTURE.md`
  ("MFA para administradores e funções sensíveis"), `07_MODULE_SPECIFICATIONS.md` (perfis privilegiados)

## Contexto

Hoje o login é só e-mail e senha (ADR-0015). Quem é dono ou administrador pode ligar o Mercado Pago da loja,
trocar papéis da equipe e anonimizar clientes. Uma senha vazada basta para isso. A especificação pede um
segundo fator para essas pessoas e ações.

## Decisão

1. **Código de 6 dígitos de aplicativo autenticador (TOTP, RFC 6238).** SHA-1, 30 segundos, aceita o período
   anterior e o seguinte (relógio do celular adiantado ou atrasado). Funciona com Google Authenticator,
   Microsoft Authenticator, Authy e similares. Implementado com a biblioteca padrão do Python (`hmac`), **sem
   dependência nova**. SMS e e-mail ficam de fora: são mais fracos e custam por envio.
2. **Segredo cifrado.** 20 bytes aleatórios por pessoa, gravados cifrados com a chave da plataforma
   (`API_PAYMENTS_KEY`, AES-256-GCM, ADR-0023 §2) e ligados ao usuário e ao campo (`<user_id>:mfa_totp`).
   Sem a chave configurada, a ativação responde 409 `mfa_indisponivel`. O segredo só aparece uma vez, na
   ativação (texto e endereço `otpauth://` para o QR Code); nunca em log.
3. **Cada código vale uma vez.** Guardamos o último período usado; um código igual ou anterior é recusado.
4. **Códigos de recuperação.** 10 códigos `XXXXX-XXXXX` (letras e números sem ambiguidade), mostrados uma vez
   na ativação, guardados só como SHA-256 (têm entropia alta, não precisam de hash lento). Cada um vale uma
   vez. Dá para gerar outros 10 (os antigos deixam de valer) informando um código válido.
5. **Login em duas etapas.**
   - `POST /auth/login` com senha certa e verificação ligada responde **202** com `MfaChallengeOut`
     (`challenge` opaco e validade), **sem cookie**. Quem não ligou continua recebendo 200 e a sessão, como hoje.
   - `POST /auth/mfa/verify` com `challenge` e `code` (do aplicativo ou de recuperação) cria a sessão e
     devolve 200 `SessionOut` com o cookie.
   - O desafio vale 5 minutos e fica no Redis só como hash. 5 códigos errados descartam o desafio (volta para
     a senha). Sem Redis, falha fechada (503), como o login.
   - A sessão guarda **quando** passou pela segunda etapa (`user_sessions.mfa_verified_at`).
6. **Ativar e desativar pela própria pessoa** (`/me/mfa`, qualquer usuário logado):
   - `GET /me/mfa` — situação (ligada, obrigatória para o papel, códigos de recuperação restantes);
   - `POST /me/mfa/setup` — gera um segredo **pendente** (substitui um pendente anterior) e devolve texto e
     `otpauth://`; ainda não liga nada;
   - `POST /me/mfa/confirm` com o primeiro código — liga, devolve os 10 códigos de recuperação e marca a
     sessão atual como verificada;
   - `POST /me/mfa/recovery-codes` com um código válido — gera outros 10;
   - `POST /me/mfa/disable` com um código válido — desliga e apaga segredo e códigos.
   Ao ligar ou desligar, as **outras** sessões da pessoa são encerradas.
7. **Ações sensíveis exigem a segunda etapa.** As permissões `pagamentos.configurar`, `membros.gerenciar` e
   `clientes.anonimizar` (hoje só dono e administrador as têm) passam a exigir que a sessão tenha passado pela
   segunda etapa. A conferência fica em um único lugar: a dependência `require_permission` (ADR-0017).
   - Sem verificação ligada: 403 `mfa_obrigatorio` com `details.acao = "ativar"` (a tela leva para
     **Ativar verificação em duas etapas**).
   - Ligada, mas sessão sem a segunda etapa: 403 `mfa_obrigatorio` com `details.acao = "entrar_de_novo"`.
   - `API_MFA_REQUIRED_FOR_SENSITIVE` (padrão **ligado**) existe só para testes e emergência.
   - O futuro painel de superadministrador (sem código ainda) exige a segunda etapa em tudo.
8. **Registro.** Ligar, desligar, gerar códigos e usar um código de recuperação viram eventos da conta
   (`user_security_events`: usuário, ação, sessão e data, sem código nem segredo). Não usamos o `audit_log`,
   que pertence a uma empresa (ADR-0018); estes eventos são da pessoa. `GET /me/mfa` mostra os últimos.
9. **Recuperação de quem perdeu o celular e os códigos:** fica com o suporte SysOrdem (chamado), por
   comando no servidor que desliga a verificação daquela pessoa e registra o evento. Não há "desligar por
   e-mail", que anularia o segundo fator.

## Consequências

- Uma senha vazada não basta para mexer em pagamento, equipe ou dados de clientes.
- Dono e administrador precisam ativar a verificação antes da primeira ação sensível. A tela mostra o caminho.
- Os erros novos são `codigo_invalido` (401 no login, 422 na ativação), `desafio_expirado` (401),
  `mfa_obrigatorio` (403), `mfa_indisponivel` e `mfa_ja_ativa` / `mfa_nao_ativa` (409) e `tentativas_demais` (429).
- Migração nova (só acrescenta colunas e tabelas; não apaga nem transforma dados).

## Alternativas descartadas

- **SMS / e-mail com código:** mais fracos (troca de chip, e-mail invadido) e com custo por envio.
- **Chave de segurança (WebAuthn/passkey):** melhor proteção, mas exige telas e testes de navegador mais
  complexos; pode entrar depois sem mudar o fluxo do item 5 (outro tipo de `code`).
- **Biblioteca `pyotp`:** o algoritmo tem 15 linhas com `hmac`; uma dependência a menos para manter.
