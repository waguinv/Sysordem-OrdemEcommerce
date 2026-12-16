#!/usr/bin/env bash
# Instala SÓ o site do Ordem+ E-commerce no nginx. Não lê nem altera os outros sites do servidor.
# Se a configuração não passar em "nginx -t", volta ao que havia antes e não recarrega nada.
# Pede a senha da documentação (/docs) na primeira vez; ela fica só no servidor.
# Uso: sudo ./instalar_nginx.sh               (sem terminal: a senha vem de DOCS_SENHA)
#      sudo ./instalar_nginx.sh --substituir  (site já instalado: troca pela versão do Git e, se já houver
#                                              certificado, reaplica o HTTPS na hora)
set -euo pipefail
raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DOMINIO="lojavirtual.sysordemsistemas.com.br"
site="/etc/nginx/sites-available/$DOMINIO"
link="/etc/nginx/sites-enabled/$DOMINIO"
snippet="/etc/nginx/snippets/lojavirtual-seguranca.conf"
cabecalhos="/etc/nginx/snippets/lojavirtual-cabecalhos.conf"
senhas="/etc/nginx/lojavirtual-docs.htpasswd"
certificado="/etc/letsencrypt/live/$DOMINIO/fullchain.pem"

# O certbot acrescenta o HTTPS neste arquivo. Copiar de novo apagaria o certificado da configuração.
substituir=0
[ "${1:-}" = "--substituir" ] && substituir=1
if [ -e "$site" ] && [ "$substituir" != 1 ]; then
  echo "O site já existe em $site. Nada foi alterado."
  echo "Para substituir (o HTTPS é reaplicado na hora), use: --substituir"
  exit 1
fi

nginx -t  # Se já houver erro de outro site, não mexe em nada.

# Cópia do que existe hoje, para voltar exatamente a ele se algo falhar.
copia="$(mktemp -d)"
trap 'rm -rf "$copia"' EXIT
for f in "$site" "$snippet" "$cabecalhos"; do
  [ -e "$f" ] && cp -a "$f" "$copia/$(basename "$f")"
done
tinha_link=0
[ -e "$link" ] && tinha_link=1

voltar() {
  for f in "$site" "$snippet" "$cabecalhos"; do
    if [ -e "$copia/$(basename "$f")" ]; then cp -a "$copia/$(basename "$f")" "$f"; else rm -f "$f"; fi
  done
  [ "$tinha_link" = 1 ] || rm -f "$link"
  [ "$criou_senhas" = 1 ] && rm -f "$senhas"
  return 0
}

criou_senhas=0
if [ ! -s "$senhas" ]; then
  command -v openssl > /dev/null || { echo "Falta o programa openssl. Nada foi alterado."; exit 1; }
  if [ -n "${DOCS_SENHA:-}" ]; then
    hash="$(printf '%s' "$DOCS_SENHA" | openssl passwd -apr1 -stdin)"
  else
    echo "Escolha a senha da documentação da API (usuário: ordem). Ela não aparece ao digitar."
    hash="$(openssl passwd -apr1)"
  fi
  ( umask 027; printf 'ordem:%s\n' "$hash" > "$senhas" )
  # O nginx lê o arquivo com o próprio usuário (www-data no Ubuntu).
  chgrp www-data "$senhas" 2> /dev/null || chmod 644 "$senhas"
  criou_senhas=1
fi

mkdir -p /etc/nginx/snippets
install -m 644 "$raiz/infra/nginx/lojavirtual-cabecalhos.conf" "$cabecalhos"
install -m 644 "$raiz/infra/nginx/lojavirtual-seguranca.conf" "$snippet"
install -m 644 "$raiz/infra/nginx/lojavirtual.conf" "$site"
ln -sf "$site" "$link"

if ! nginx -t; then
  voltar
  echo "Configuração recusada: voltou ao que havia antes. O nginx não foi recarregado."
  exit 1
fi

# Substituição com certificado já emitido: reaplica o HTTPS (sem pedir certificado novo) antes de recarregar,
# para o site não ficar só em HTTP.
if [ "$substituir" = 1 ] && [ -e "$certificado" ]; then
  if ! certbot --nginx -d "$DOMINIO" --reinstall --redirect --non-interactive; then
    voltar
    nginx -t && systemctl reload nginx
    echo "O certbot falhou: voltou ao que havia antes. Veja a mensagem acima."
    exit 1
  fi
  systemctl reload nginx
  echo "Site substituído, com HTTPS."
  exit 0
fi

systemctl reload nginx
echo "Site instalado em HTTP. Próximo passo: sudo certbot --nginx -d $DOMINIO"
