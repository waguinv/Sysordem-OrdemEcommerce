# Implantação no servidor (lojavirtual.sysordemsistemas.com.br)

Passo a passo para o dono. **Todos os comandos rodam no terminal do servidor (Linux)**, não no PowerShell do Windows.
O servidor é compartilhado com o gestor, a central e o app: estes scripts só criam coisas com o nome `lojavirtual`
(contêineres, rede, volumes, site do nginx, agendamento) e nunca mexem nos outros sistemas.

**Nunca** mande senhas, tokens ou chaves pelo chat, nem tire print deles. Quando um passo pedir um valor secreto,
você mesmo cola no servidor.

## O que fica onde
| Onde | O quê |
|---|---|
| `/opt/lojavirtual` | o código (clone do GitHub) |
| `/opt/lojavirtual/infra/deploy/.env.producao` | senhas e chaves (só o root lê; nunca vai para o Git) |
| `/etc/lojavirtual/git-credenciais` | token de leitura do GitHub (só o root lê) |
| `/var/www/lojavirtual` | `versao.json` e a página "sistema em atualização" |
| `/var/backups/lojavirtual` | backups do banco |
| porta `8021` (só 127.0.0.1) | API, que o nginx atende em `/api` |
| porta `8022` (só 127.0.0.1) | app web (loja e painel), que o nginx atende no resto do domínio |

## 1. Token de leitura do GitHub (o repositório é privado)
1. No GitHub: foto do perfil > **Settings** > **Developer settings** > **Personal access tokens** > **Fine-grained tokens** >
   **Generate new token**.
2. Nome: `servidor lojavirtual`. Validade: 1 ano (anote para renovar). **Repository access**: só `Sysordem-OrdemEcommerce`.
3. **Permissions** > Repository: **Contents: Read-only** e **Actions: Read-only**. Nada mais.
4. Gere e copie o token (ele aparece uma vez só).

No servidor:
```
sudo install -d -m 700 /etc/lojavirtual
```
```
sudo nano /etc/lojavirtual/git-credenciais
```
Escreva uma única linha, trocando `SEU_TOKEN` pelo token copiado, salve (Ctrl+O, Enter) e saia (Ctrl+X):
`https://x-access-token:SEU_TOKEN@github.com`
```
sudo chmod 600 /etc/lojavirtual/git-credenciais
```

## 2. Baixar o código e conferir o servidor (só leitura)
```
sudo git -c credential.helper= -c credential.helper="store --file=/etc/lojavirtual/git-credenciais" clone https://github.com/waguinv/Sysordem-OrdemEcommerce.git /opt/lojavirtual
```
```
sudo git -C /opt/lojavirtual config --add credential.helper "" && sudo git -C /opt/lojavirtual config --add credential.helper "store --file=/etc/lojavirtual/git-credenciais"
```
O `credential.helper` vazio faz o git da loja ignorar o helper global do root. O servidor é compartilhado, e esse helper
pode guardar o token de outros sistemas: sem permissão de ler o CI daqui, a atualização automática ficaria parada em
"aguardando o CI". O instalador da atualização automática (passo 7) refaz essa configuração.
```
sudo bash /opt/lojavirtual/infra/deploy/verificar_servidor.sh
```
A verificação não altera nada e não mostra senhas. Mande o resultado no chat antes de seguir: ela confirma memória,
disco, porta 8021 livre, rede sem conflito e o DNS.

## 3. Senhas e chaves
```
cd /opt/lojavirtual/infra/deploy
```
```
sudo cp .env.example .env.producao && sudo chmod 600 .env.producao
```
Gere um valor para cada linha `troque-por-um-valor-gerado` (rode uma vez por linha e cole o resultado):
```
openssl rand -hex 32
```
Chave de cifra dos tokens do Mercado Pago e do Melhor Envio (`API_PAYMENTS_KEY`):
```
python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```
Abra o arquivo e preencha, incluindo `API_ME_CLIENT_ID` e `API_ME_CLIENT_SECRET` do aplicativo do sandbox do Melhor Envio:
```
sudo nano .env.producao
```
Guarde uma cópia do `.env.producao` **fora do servidor** (gerenciador de senhas). Sem a `API_PAYMENTS_KEY`, cada loja precisa
conectar de novo o Mercado Pago e o Melhor Envio.

## 4. Site no nginx e HTTPS
```
sudo ./instalar_nginx.sh
```
Ele pede uma senha para a documentação da API (`/docs`, usuário `ordem`). Depois:
```
sudo certbot --nginx -d lojavirtual.sysordemsistemas.com.br
```

### Atualizar o site do nginx (quando `infra/nginx/` mudar)
A atualização automática não mexe no nginx. Quando um PR muda `infra/nginx/`, rode no servidor, depois que a versão
nova estiver no ar:
```
cd /opt/lojavirtual/infra/deploy && sudo ./instalar_nginx.sh --substituir
```
Ele troca só o site do Ordem+, reaplica o HTTPS do certificado que já existe (sem pedir outro) e, se algo falhar,
volta sozinho ao que havia antes. Os outros sites do servidor não são tocados.

## 5. Implantar
```
sudo ./implantar.sh
```
Pode ser repetido: faz backup antes de migrar e preserva os dados. Confira no navegador:
`https://lojavirtual.sysordemsistemas.com.br/versao.json`.

## 6. Seu usuário
Troque o e-mail e o nome; a senha é pedida na tela e não aparece:
```
sudo ./compose.sh exec api python -m sysordem_api.cli criar-usuario --email voce@exemplo.com.br --nome "Seu nome"
```

## 7. Atualização automática e backup diário
```
sudo ./instalar_atualizacao_automatica.sh
```
A cada 10 minutos o servidor confere o GitHub e só implanta commit novo do `main` com **todo** o CI aprovado.
Acompanhe com `journalctl -u lojavirtual-atualizar -n 50`. Para desligar: `sudo ./instalar_atualizacao_automatica.sh --remover`.

Backup diário às 3h:
```
(sudo crontab -l 2>/dev/null; echo "0 3 * * * /opt/lojavirtual/infra/deploy/backup.sh") | sudo crontab -
```
Copie os backups para fora do servidor de tempos em tempos. Eles não incluem as imagens da marca (logos), que a loja pode enviar de novo.

### Backup cifrado e restauração testada (SEC-001)
1. Crie a chave uma vez (fica em `infra/deploy/backup.key`, fora do Git, só o root lê):
   ```
   sudo ./criar_chave_backup.sh
   ```
   Daí em diante os backups saem cifrados (`.sql.gz.gpg`, AES-256). Sem a chave, saem sem cifra e com aviso.
2. **Guarde uma cópia da chave fora do servidor** (no gerenciador de senhas), longe das cópias dos backups. Sem ela, um
   backup cifrado não abre. Nunca mande a chave por chat ou e-mail.
3. Prove que o backup volta, restaurando num banco separado (o da loja não é tocado):
   ```
   sudo ./testar_restauracao.sh
   ```
   Agendamento semanal sugerido (domingo, 4h):
   ```
   (sudo crontab -l 2>/dev/null; echo "0 4 * * 0 /opt/lojavirtual/infra/deploy/testar_restauracao.sh >> /var/log/lojavirtual-restauracao.log 2>&1") | sudo crontab -
   ```

## Comandos úteis
- Situação: `sudo ./compose.sh ps`
- Registros da API: `sudo ./compose.sh logs --tail 50 api`
- Uma requisição pelo código mostrado na tela de erro: `sudo ./compose.sh logs api | grep <código>` (registros em JSON, sem dados pessoais)
- **Nunca** rode `docker compose` na raiz do repositório no servidor: aquele arquivo é o de desenvolvimento, com o nome de
  projeto `sysordem`, que no servidor já pertence a outro sistema. Use sempre o `compose.sh` desta pasta.
- **Nunca** rode `docker system prune`, `docker volume prune` nem `docker compose down -v`: apagam dados deste e de outros sistemas.

## Ensaio no CI
O job "Ensaio da implantação" roda estes mesmos scripts numa máquina do GitHub a cada PR: instala o site ao lado de
um site vizinho (que precisa continuar igual), implanta, cria um usuário, roda o `teste_fumaca.sh`, implanta de novo,
restaura o backup num banco separado e ensaia a atualização automática (`ensaio_atualizacao.sh`).
