#!/usr/bin/env bash
# Prova que o backup volta (SEC-001): restaura o backup mais recente (ou o arquivo informado) num banco SEPARADO,
# confere e apaga esse banco. Não toca no banco da loja. Aceita backup cifrado (.gpg) e sem cifra (.gz).
# Uso: sudo ./testar_restauracao.sh [arquivo]
# Agendamento sugerido (semanal, domingo 4h): 0 4 * * 0 /opt/lojavirtual/infra/deploy/testar_restauracao.sh
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/lojavirtual}"
BACKUP_CHAVE="${BACKUP_CHAVE:-$dir/backup.key}"
BANCO="restauracao_teste"
compose="$dir/compose.sh"

arquivo="${1:-$(ls -t "$BACKUP_DIR"/lojavirtual-*.sql.gz "$BACKUP_DIR"/lojavirtual-*.sql.gz.gpg 2>/dev/null | head -1 || true)}"
[ -n "$arquivo" ] && [ -f "$arquivo" ] || { echo "Nenhum backup encontrado em $BACKUP_DIR."; exit 1; }

ler() {
  case "$arquivo" in
    *.gpg)
      [ -s "$BACKUP_CHAVE" ] || { echo "Backup cifrado e sem a chave $BACKUP_CHAVE." >&2; return 1; }
      gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$BACKUP_CHAVE" --decrypt "$arquivo" ;;
    *) cat "$arquivo" ;;
  esac
}
sql() { "$compose" exec -T postgres psql -q -v ON_ERROR_STOP=1 -U lojavirtual "$@"; }
valor() { "$compose" exec -T postgres psql -U lojavirtual -d "$BANCO" -Atc "$1"; }
limpar() { sql -d postgres -c "DROP DATABASE IF EXISTS $BANCO" > /dev/null 2>&1 || true; }

limpar
trap limpar EXIT
sql -d postgres -c "CREATE DATABASE $BANCO" > /dev/null
ler | gzip -dc | sql -d "$BANCO" > /dev/null

versao="$(valor "select version_num from alembic_version")"
tabelas="$(valor "select count(*) from information_schema.tables where table_schema = 'public'")"
empresas="$(valor "select count(*) from tenants")"
usuarios="$(valor "select count(*) from users")"
[ -n "$versao" ] && [ "$tabelas" -gt 10 ] || { echo "Restauração INCOMPLETA: versão '$versao', $tabelas tabelas."; exit 1; }
echo "Restauração OK: $(basename "$arquivo") → versão $versao, $tabelas tabelas, $empresas empresas, $usuarios usuários."
