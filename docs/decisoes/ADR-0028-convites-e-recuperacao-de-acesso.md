# ADR-0028 — Convites e recuperação de acesso por e-mail (FND-004)

Data: 13/12/2026 · Situação: aceita · Faixa A · Relacionadas: ADR-0015, ADR-0016, ADR-0017

## Contexto
Até aqui uma pessoa só entrava numa empresa criando a própria empresa: não havia como o dono chamar a equipe, nem
como recuperar uma senha esquecida. O ADR-0015 deixou os dois para a FND-004, que dependia de um provedor de e-mail
ainda não escolhido.

## Decisão
1. **E-mail por SMTP genérico**, atrás de uma interface `EmailProvider`. Qualquer provedor transacional com SMTP
   serve (Brevo, Amazon SES, Mailgun, Google Workspace…): trocar de provedor é só configuração
   (`API_SMTP_*`, `API_EMAIL_FROM`). A escolha do provedor de produção fica para antes do lançamento **[verificar]**
   preço, limites e reputação de entrega. Sem SMTP configurado, nada é enviado e as respostas dizem isso.
2. **Tokens de uso único:** 256 bits aleatórios; o banco guarda só o hash SHA-256 (como as sessões, ADR-0015).
   O link vai para o app web com o token no fragmento (`/convite#token=…`, `/nova-senha#token=…`), que o navegador
   não envia a servidores nem a logs; o app devolve o token no **corpo** da requisição, nunca na URL da API.
3. **Convite:** quem tem `membros.gerenciar` convida um e-mail com um papel; só dono convida dono (ADR-0017).
   Vale 7 dias; convidar de novo cancela o link anterior. Aceita quem tem aquele e-mail: logado com ele, ou criando
   a conta na hora (nome e senha). Conta já existente precisa entrar antes. Ao aceitar, o vínculo nasce com o papel
   do convite. Convites ficam na tabela `tenant_invites` com RLS da empresa; a leitura pelo token usa uma política
   que só enxerga a linha daquele hash (mesmo padrão do webhook de pagamento).
4. **Recuperação de senha:** o pedido responde sempre 202, exista ou não a conta, com limite por e-mail e por IP.
   O link vale 1 hora; pedir de novo invalida o anterior. Trocar a senha encerra **todas** as sessões da conta.
5. **Auditoria e logs sem dado pessoal:** convite criado, cancelado e aceito entram na trilha da empresa com o papel,
   não com o e-mail. Logs registram só códigos e tipo de erro; nunca token, link ou endereço.
6. **Envio na própria requisição**, com tempo-limite curto: o convite informa `email_sent` para a pessoa reenviar se
   falhar; o pedido de senha envia em segundo plano para o tempo de resposta não revelar se a conta existe. Uma fila
   de saída com novas tentativas pode vir depois, se o volume pedir.

## Alternativas rejeitadas
- **SDK de um provedor específico:** prende a um fornecedor antes de comparar preço e entrega.
- **Token na URL da API (`/invites/{token}`):** apareceria em logs de acesso e do proxy.
- **Fila de saída já agora:** guardaria o link com o token no banco até o envio; sem volume que justifique.
