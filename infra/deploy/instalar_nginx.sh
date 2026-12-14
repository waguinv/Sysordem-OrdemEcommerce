#!/usr/bin/env bash
# Instala SÓ o site do Ordem+ E-commerce no nginx. Não lê nem altera os outros sites do servidor.
# Se a configuração não passar em "nginx -t", desfaz a própria instalação e não recarrega nada.
# Pede a senha da documentação (/docs) na primeira vez; ela fica só no servidor.
# Uso: sudo ./instalar_nginx.sh            (sem terminal: a senha vem de DOCS_SENHA)
set -euo pipefail
raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DOMINIO="lojavirtual.sysordemsistemas.com.br"
site="/etc/nginx/sites-available/$DOMINIO"
link="/etc/nginx/sites-enabled/$DOMINIO"
snippet="/etc/nginx/snippets/lojavirtual-seguranca.conf"
senhas="/etc/nginx/lojavirtual-docs.htpasswd"

# O certbot acrescenta o HTTPS neste arquivo. Copiar de novo apagaria o certificado da configuração.
if [ -e "$site" ] && [ "${1:-}" != "--substituir" ]; then
  echo "O site já existe em $site. Nada foi alterado."
  echo "Para substituir (e depois rodar o certbot de novo), use: --substituir"
  exit 1
fi

nginx -t  # Se já houver erro de outro site, não mexe em nada.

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
install -m 644 "$raiz/infra/nginx/lojavirtual-seguranca.conf" "$snippet"
install -m 644 "$raiz/infra/nginx/lojavirtual.conf" "$site"
ln -sf "$site" "$link"

if ! nginx -t; then
  rm -f "$link" "$site" "$snippet"
  [ "$criou_senhas" = 1 ] && rm -f "$senhas"
  echo "Configuração recusada: instalação desfeita. O nginx não foi recarregado."
  exit 1
fi
systemctl reload nginx
echo "Site instalado em HTTP. Próximo passo: sudo certbot --nginx -d $DOMINIO"
