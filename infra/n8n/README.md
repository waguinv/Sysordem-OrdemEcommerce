# Fluxo do n8n: avisos da loja (AUT-001, ADR-0036)

`avisos-da-loja.json` recebe os avisos da loja, confere a assinatura e manda um e-mail em português para o endereço escolhido em cada empresa.

O fluxo vai para o **n8n que já existe no servidor**. Esse n8n fica fora da atualização automática, então quem importa e liga o fluxo é o dono.

## O que o fluxo faz
1. **Webhook Ordem+** recebe o `POST` da loja em `/webhook/ordem-mais-avisos`.
2. **Calcular assinatura** (nó Crypto) refaz o HMAC-SHA256 de `timestamp.corpo` com o segredo.
3. **Conferir e montar e-mail** (nó Code) faz quatro coisas:
   - Recusa a assinatura errada e o aviso com mais de 5 minutos de diferença no horário. O n8n responde erro, e a loja tenta de novo e mostra a falha em "Últimas entregas".
   - Descarta aviso repetido, conferindo os 500 últimos ids.
   - Monta o assunto e o texto do e-mail.
4. **Enviar?** e **Enviar e-mail** mandam o e-mail pelo SMTP configurado no n8n.

## Passo a passo (uma vez só)

**1. Gerar o segredo.** No terminal do servidor (Linux, não no PowerShell do Windows), rode:
```
openssl rand -hex 32
```
O código que sai é o segredo. Não o cole no chat nem no Git.

**2. Configurar o segredo na loja.** No servidor, edite `/opt/lojavirtual/infra/deploy/.env.producao` (`sudo nano`) e preencha:
```
API_AUTOMATION_WEBHOOK_URL=https://SEU-N8N/webhook/ordem-mais-avisos
API_AUTOMATION_SECRET=o-segredo-do-passo-1
```

**3. Importar no n8n:**
1. Abra **Workflows → Import from File** e escolha `avisos-da-loja.json`.
2. No nó **Calcular assinatura**, crie a credencial **Crypto** e coloque o mesmo segredo em **Hmac Secret**.
3. No nó **Enviar e-mail**, escolha (ou crie) a credencial **SMTP** e troque o remetente `TROQUE-pelo-remetente@...`.
4. Salve e **ative** o fluxo.

**4. Reiniciar a loja** para ela ler as variáveis novas. No terminal do servidor:
```
sudo bash /opt/lojavirtual/infra/deploy/implantar.sh
```
O script faz backup antes, como em toda implantação.

**5. Testar.** Ligue os avisos com o seu e-mail e envie o evento de teste. Até a tela de Automações ficar pronta (faixa B), peça ao Claude Code para fazer isso pela API. Em até um minuto chega o e-mail "Teste das automações do Ordem+", e a entrega aparece como `entregue`.

## Situação
- **Verificado:**
  - O corpo que o n8n recompõe (`JSON.stringify` do corpo recebido) é igual, byte a byte, ao que a loja assina, inclusive com acentos e emoji.
  - O código do nó Code foi ensaiado fora do n8n com os 5 tipos de aviso, um aviso repetido, um segredo errado e um aviso atrasado.
- **NÃO verificado:** a importação no n8n do servidor e o e-mail chegando de verdade. Isso depende do passo a passo acima.
