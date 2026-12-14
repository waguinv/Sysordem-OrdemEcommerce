# ADR-0033: Implantação no servidor compartilhado SysOrdem

- **Status:** proposto (DEP-001)
- **Data:** 13/12/2026
- **Relacionados:** `15_DEVOPS_DEPLOYMENT.md`, ADR-0016 (papéis do banco), ADR-0024 (worker), ADR-0025 (armazenamento),
  padrão SysOrdem §3, §4 e §7; implementação de referência: `infra/deploy` do MercadoPilot

## Contexto

O dono decidiu que o sistema roda em `https://lojavirtual.sysordemsistemas.com.br`, no servidor compartilhado SysOrdem
(o mesmo do gestor, da central e do app). O teste da conexão com o Melhor Envio no sandbox precisa do endereço de volta
(callback) no ar. O frontend (faixa B) ainda não existe na `main`.

## Decisão

1. **Compose de produção próprio** em `infra/deploy/docker-compose.yml`, projeto `lojavirtual`: postgres, redis,
   armazenamento (SeaweedFS), API e worker, cada um com limite de memória. Rede própria `172.31.251.0/24`; nenhum serviço
   publica porta, exceto a API em `127.0.0.1:8021`. Migração e criação do bucket são etapas (`run --rm`), não serviços.
2. **Segredos num só arquivo** (`infra/deploy/.env.producao`, `chmod 600`, ignorado pelo Git). O `compose.sh` repassa
   à API e ao worker **só as linhas `API_*`**: a senha do dono do banco fica com o postgres e com a migração (ADR-0016).
   Variável vazia conta como ausente na API (`env_ignore_empty`), para `API_ME_CLIENT_ID=` desligar o recurso em vez de
   quebrar a subida.
3. **nginx do servidor** atende o domínio e repassa `/api/` à API, sobrescrevendo `X-Forwarded-For`; a API só aceita
   esse cabeçalho do gateway da rede (`API_TRUSTED_PROXIES=172.31.251.1`). O `instalar_nginx.sh` cria só o site
   `lojavirtual` e desfaz tudo se o `nginx -t` falhar. HTTPS pelo `certbot --nginx`.
4. **Página provisória** e `versao.json` em `/var/www/lojavirtual` até as telas da faixa B. O aviso de versão no app
   fica para a faixa B; o `versao.json` já é publicado para a conferência pelo chat.
5. **`API_ENV=staging` enquanto não houver clientes:** a documentação `/docs` fica disponível, **atrás de senha no nginx**,
   para testar as conexões (Melhor Envio, Mercado Pago) sem as telas. Antes do primeiro cliente: `API_ENV=production`.
6. **Atualização automática** no padrão SysOrdem: agendamento do systemd a cada 10 minutos, implanta só commit novo do
   `main`, em avanço fast-forward, com **todas** as execuções do CI aprovadas; compara com o `versao.json` no ar; não
   tenta de novo uma versão que falhou. Como o repositório é **privado**, o servidor usa um token *fine-grained* só de
   leitura (Contents e Actions, só este repositório), guardado em `/etc/lojavirtual/git-credenciais` (`chmod 600`).
   Nenhuma chave do servidor fica no GitHub.
7. **Backup** do banco antes de cada migração e diário (cron), com conferência de integridade. As imagens da marca
   não entram no backup nesta etapa.
8. **Ensaio no CI** (job `ensaio-implantacao`): os mesmos scripts sobem o sistema ao lado de um site vizinho, que precisa
   continuar idêntico; teste de fumaça; reimplantação com dados preservados; restauração do backup; e os cenários da
   atualização automática contra um GitHub falso.

## Consequências

- O token do servidor vence (validade máxima de 1 ano): renovar antes, senão as atualizações param (o código no ar
  continua funcionando).
- Quando o frontend chegar, o nginx passa a servir a interface e o proxy confiável da API muda (o app web passa a ser
  o intermediário); isso entra num PR próprio.
- Imagens da marca sem backup até uma etapa própria (ou armazenamento externo S3).
- Nada disto foi executado no servidor real; só no ensaio do CI.
