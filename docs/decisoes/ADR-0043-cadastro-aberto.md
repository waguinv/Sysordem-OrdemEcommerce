# ADR-0043 — Cadastro aberto (criar conta sem convite)

- **Situação:** aceita
- **Data:** 16/12/2026
- **Tarefa:** SUB-001 (API na faixa A, tela na faixa B)
- **Base:** ADR-0040, decisão 1 do dono ("a pessoa se cadastra e cria a empresa sozinha"), ADR-0015 (sessão em
  cookie), ADR-0028 (convites e troca de senha).

## Contexto

O ADR-0040 decidiu pelo cadastro aberto com 14 dias de teste grátis, e a criação de empresa já nasce no plano
`teste`. Faltava o primeiro passo: hoje uma conta só nasce por convite ou pelo comando `criar-usuario` no servidor.

## Decisão

1. **Rota:** `POST /api/v1/auth/signup` com `name`, `email` e `password` (as mesmas regras da senha nova do
   ADR-0028: de 10 a 256 caracteres). Sem login; exige o cabeçalho CSRF como as demais rotas que gravam.
2. **Cria só a conta.** A resposta é 201 com a sessão (cookie, igual ao login). A empresa é criada logo depois, na
   tela de empresas (`POST /tenants`), que já aplica o teste grátis (ADR-0040). Assim há uma regra só para criar
   empresa.
3. **E-mail já cadastrado:** 409 `email_ja_cadastrado`, com o caminho para entrar ou trocar a senha. Isso revela que
   o e-mail tem conta; o risco é aceito porque o limite abaixo impede a varredura em massa, e esconder a resposta
   exigiria confirmar o e-mail antes, o que depende de e-mail configurado (opcional hoje).
4. **Limites:** por IP (`access_max_per_ip` na janela do login) e por e-mail (`access_max_per_email`). Sem o Redis,
   a rota falha fechada (503), como o login.
5. **Interruptor:** `API_SIGNUP_ENABLED` (padrão: ligado). Desligado, a rota responde 403 `cadastro_fechado`; serve
   para conter abuso sem publicar versão nova.
6. **Logs e auditoria:** o log registra só "conta criada pelo cadastro aberto", sem e-mail, nome ou IP. A conta não
   pertence a nenhuma empresa ainda, então não há registro na auditoria da empresa; a criação da empresa entra
   nela, como hoje.

## Consequências

- Qualquer pessoa cria conta e começa o teste sem falar com a SysOrdem.
- E-mail não é confirmado nesta versão. Quando o e-mail estiver configurado em produção, um ADR próprio pode exigir
  a confirmação antes da primeira empresa.
- **Pendente do dono antes de divulgar o cadastro:** termos de uso e política de privacidade (LGPD). A tela mostra
  o aviso com os links quando os textos existirem.

## Alternativas descartadas

- **Criar conta e empresa numa chamada só:** duplicaria a regra de criação de empresa (endereço, plano, teste).
- **Responder sempre 202 e mandar link por e-mail:** esconde quem tem conta, mas deixa o cadastro dependente de
  e-mail, que é opcional na implantação.

## Implementação (parte 2, 16/12/2026)

- `access/service.py::signup` e a rota em `access/router.py`; e-mail em minúsculas; corrida de dois cadastros iguais
  vira 409 pelo índice único.
- Endereços das telas do app web reservados (`convite`, `nova-senha`, `cadastro`, `criar-conta`, `termos`,
  `privacidade` e outros); um teste acusa tela nova em `apps/web/src/app` sem reserva.
- Testes: `tests/test_cadastro.py` (conta e sessão, empresa no teste grátis, 409, 422, CSRF, interruptor, limite,
  log sem dados pessoais) e `tests/test_cadastro_unit.py`.
