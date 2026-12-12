# 21 — Suporte padrão SysOrdem em todas as empresas

> **Pedido do responsável (12/12/2026):** implantar no Ordem+ E-commerce a **estrutura padrão de suporte da SysOrdem Sistemas**, a mesma do **SysOrdem ADM Clínicas** (SysOrdem Saúde), valendo para **todas as empresas** (tenants), em todos os planos.
>
> **Referências (outros repositórios da SysOrdem):**
> - SysOrdem Central — `UNIVERSO-SYSORDEM.md` (seção "Conectar um produto ao suporte da Central") e o contrato `docs/support/CENTRAL_CONTRACT.md` do SysOrdem Mobile.
> - SysOrdem ADM Clínicas — `docs/14-suporte-remoto.md`, `src/modules/central/` (fila e assinatura), `src/modules/remote-support/`, `src/lib/screens.ts` (códigos de tela).
> - SysOrdem Remote Support — `docs/integracao/suporte-remoto-pelos-produtos.md`.
>
> Backlog: **SUP-001** (faixa A, backend) e **SUP-002** (faixa B, telas). Antes de implementar, conferir a versão vigente dos contratos nesses repositórios; este documento resume, não substitui.

## 1. O que a empresa vê (igual ao ADM Clínicas)

| Código | Tela | O que faz |
|---|---|---|
| `SUP-01` | **Preciso de ajuda** | Botão fixo no painel. Formulário com relato e urgência; leva sozinho o **código da tela** de onde o usuário veio. Abre um chamado no SysOrdem Central. |
| `SUP-03` | **Meus chamados** | Chamados da empresa com protocolo (`CTR-00001`), situação e resposta da SysOrdem. Resposta nova acende o sino do usuário. |
| — | **Suporte remoto** (cartão em Preciso de ajuda) | "Iniciar suporte remoto": abre a página do SysOrdem Remote Support (RustDesk já configurado). O técnico só entra com **duas autorizações**: a da página e a da janela do RustDesk. |
| — | **WhatsApp do suporte** | Alternativa sempre disponível: `wa.me/<número da SysOrdem>` com nome e código da empresa e nome do usuário. Número configurável pela plataforma. |

- **Código de tela:** toda tela do painel tem um código fixo (ex.: `PED-01` pedidos, `EST-01` estoque), que nunca muda nem é reaproveitado; um teste acusa tela sem código. É o que a Central usa para ver "quais telas geram mais chamados".
- Vale para todos os planos (regra 4 e 5 do `CLAUDE.md`: mesma estrutura, sem fork; plano não tira o suporte).

## 2. Como funciona por trás (faixa A)

### Chamados → SysOrdem Central
- Produto: `sysordem-ecommerce` (cabeçalho `X-SysOrdem-Product`). **A conferir:** cadastrar o Ordem+ E-commerce no "Universo SysOrdem" da Central (endereço de eventos e de verificação).
- Envio: `POST {SUPPORT_CENTRAL_URL}/v1/tickets`, contrato `sysordem.support.ticket/v1`, cabeçalhos `X-SysOrdem-Timestamp`, `X-SysOrdem-Signature: sha256=<HMAC("<ts>.<corpo>")>` e `Idempotency-Key`. Central responde `201 {"central_ref"}`; repetição `409` com o mesmo `central_ref`.
- **Fila persistente (outbox)** no banco, na mesma transação do chamado; o worker envia com espera exponencial (1, 2, 4… até 60 min; até 12 tentativas). `408/409/429/5xx`/rede reagendam; outros `4xx` marcam falha. Com a integração desligada nada entra na fila.
- Volta: a Central envia `sysordem.support.event/v1` (`status_changed`, `replied`) assinados do mesmo jeito para `/api/v1/suporte/central/eventos`. Conferir assinatura e janela de 300 s; idempotente. Situações: `NEW` (Novo), `IN_REVIEW` (Em análise), `RESOLVED` (Resolvido). Notas internas nunca saem da Central.

### Suporte remoto → SysOrdem Remote Support
- Cliente assinado (HMAC, segredo próprio) pede um link de sessão ao Remote Support; guarda **só** a referência do pedido, o número do chamado e as datas. **O link não é guardado** (leva token): abrir de novo gera outro e o anterior deixa de valer. Pedido com mais de 8 h, ou com chamado encerrado, dá lugar a um novo.
- O cartão consulta a situação (ex.: acesso pendente de autorização) enquanto a tela está visível.

### O que sai da plataforma (LGPD)
Só: nome e **código público** da empresa, nome e e-mail de quem pediu, código da tela, relato e urgência. **Nunca** dados de clientes finais, pedidos, CPF/CNPJ de terceiros, endereços, valores ou senhas. Coerente com `07_MODULE_SPECIFICATIONS` ("a equipe SaaS não acessa dados do cliente sem permissão operacional registrada"): o acesso remoto depende das duas autorizações da empresa e fica auditado.

### Configuração (operação)
| Variável | Uso |
|---|---|
| `SUPPORT_CENTRAL_URL` | Endereço da API da Central |
| `SUPPORT_CENTRAL_SECRET` | Segredo HMAC do produto na Central (32+ bytes) |
| `SUPPORT_INSTANCE_ID` | Ex.: `ecommerce-prod` |
| `REMOTE_SUPPORT_URL` / `REMOTE_SUPPORT_SECRET` | SysOrdem Remote Support |
| `SUPPORT_WHATSAPP` | Número do WhatsApp do suporte (valor inicial) |

Segredos vão de servidor para servidor, nunca por chat ou Git (regra 11). Sem as variáveis, o botão continua com o WhatsApp e o cartão de suporte remoto não aparece.

### Auditoria e permissões
- Abrir chamado: qualquer membro da empresa. Ver "Meus chamados": por padrão, quem abriu vê os seus; dono e administrador veem todos da empresa (**a confirmar** com o modelo do ADM Clínicas).
- Auditoria: chamado aberto, pedido de suporte remoto (link gerado), autorização do acesso.

## 3. Testes mínimos (definição de pronto)
- Assinatura e anti-replay (janela de 300 s) na ida e na volta; idempotência do chamado e dos eventos.
- Reenvio da fila (reagenda 429/5xx; falha definitiva em 4xx).
- Isolamento: empresa A não vê chamados nem pedidos de suporte remoto da empresa B.
- Nenhum dado pessoal de cliente final no corpo enviado.
- Toda tela do painel com código (faixa B).

## 4. Fora deste documento
Trilha de treinamento (`SUP-02` no ADM Clínicas) e o envio de interessados do site à Central (fila `LEAD`) podem seguir o mesmo modelo depois; registrar como tarefas próprias quando entrarem no plano.
