# ADR-0028 — Convites e recuperação de acesso por e-mail (FND-004)

Data: 13/12/2026 · Situação: aceita · Faixa A · Relacionadas: ADR-0015, ADR-0016, ADR-0017

## Contexto
Até aqui uma pessoa só entrava numa empresa criando a própria empresa: não havia como o dono chamar a equipe, nem
como recuperar uma senha esquecida. O ADR-0015 deixou os dois para a FND-004, que dependia de um provedor de e-mail
ainda não escolhido.

## Decisão
1. **E-mail por SMTP genérico**, atrás de uma interface `EmailProvider`. Qualquer provedor transacional com SMTP
   serve (Brevo, Amazon SES, Mailgun, Google Workspace…): trocar de provedor é só configuração
   (`API_SMTP_*`, `API_EMAIL_FROM`). Sem SMTP configurado, nada é enviado e as respostas dizem isso.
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

## Provedor escolhido: Brevo, plano gratuito (decisão do responsável, 13/12/2026)
- **Por quê:** grátis sem prazo e sem cartão, com SMTP incluído; cerca de 300 e-mails por dia (≈ 9 mil por mês),
  folga grande para convites e troca de senha no início. Plano pago a partir de cerca de US$ 9/mês. Valores tirados
  de comparativos de terceiros em 13/12/2026 **[verificar]** na página de preços do Brevo ao contratar.
- **Limites a acompanhar:** a conta nova passa por liberação do Brevo antes de enviar; no plano gratuito, os e-mails
  podem levar um rodapé do Brevo; passando de 300 no dia, o excedente fica numa fila limitada e o resto não sai.
  Quando o volume crescer (pedidos, avisos), comparar o plano pago com o Amazon SES (≈ US$ 0,10 por mil e-mails).
- **Configuração:** domínio remetente verificado no Brevo (registros SPF e DKIM no DNS, feitos pelo responsável);
  servidor, porta e usuário SMTP conforme o painel do Brevo em `API_SMTP_HOST`, `API_SMTP_PORT`, `API_SMTP_USER`;
  a **chave SMTP** só em `API_SMTP_PASSWORD` no `.env.producao` do servidor (`chmod 600`), nunca no Git nem no chat.
- **Situação em 13/12/2026:** conta criada; domínio `sysordemsistemas.com.br` autenticado (código Brevo, DKIM 1 e 2,
  DMARC `p=none`, no DNS do Registro.br, conferidos no DNS público); remetente
  `Ordem+ <nao-responda@sysordemsistemas.com.br>` verificado; chave SMTP gerada e guardada pelo responsável.
  Servidor `smtp-relay.brevo.com`, porta 587 (STARTTLS). Ao subir o servidor: travar a chave pelo IP dele
  (Brevo → SMTP e API → bloqueio de IPs não autorizados).
- **Endereço do sistema (decidido em 13/12/2026):** `https://lojavirtual.sysordemsistemas.com.br`, que vai em
  `API_APP_BASE_URL` (links dos convites e da troca de senha). O DNS já aponta para o servidor compartilhado dos
  sistemas SysOrdem (o mesmo de `gestor`, `central` e `app`); ainda falta o site próprio no nginx e o certificado
  HTTPS para este nome (hoje o HTTPS responde com certificado de outro nome).
- **Rastreamento de cliques (verificado em 13/12/2026):** o Brevo não deixa desligar o rastreamento de cliques do
  transacional no plano gratuito (só a pedido, no Enterprise). Envio real de teste pelo `mailer.py`, do computador do
  responsável, com o remetente acima: chegou na **caixa de entrada** (Gmail) e o link em texto simples veio **sem
  troca** (o token não passa pelo Brevo). Manter os e-mails com token em texto simples; se um dia houver versão HTML,
  conferir de novo antes de publicar.
- **Alternativas consideradas:** Resend (grátis 3 mil/mês, até 100 por dia; pago a partir de US$ 20/mês) e Amazon
  SES (mais barato em volume, configuração mais trabalhosa; condições do nível gratuito divergem entre as fontes).

## Alternativas rejeitadas
- **SDK de um provedor específico:** prende a um fornecedor antes de comparar preço e entrega.
- **Token na URL da API (`/invites/{token}`):** apareceria em logs de acesso e do proxy.
- **Fila de saída já agora:** guardaria o link com o token no banco até o envio; sem volume que justifique.
