#!/usr/bin/env bash
# Cópia do banco, com conferência. Guarda BACKUP_KEEP dias. Copie também para FORA do servidor.
# Não inclui as imagens da marca (armazenamento); elas podem ser enviadas de novo pela loja.
# Agendamento sugerido no cron do root: 0 3 * * * /opt/lojavirtual/infra/deploy/backup.sh
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/lojavirtual}"
BACKUP_KEEP="${BACKUP_KEEP:-14}"

umask 077
mkdir -p "$BACKUP_DIR"
arquivo="$BACKUP_DIR/lojavirtual-$(date +%Y%m%d-%H%M%S).sql.gz"
"$dir/compose.sh" exec -T postgres pg_dump -U lojavirtual -d lojavirtual --clean --if-exists | gzip > "$arquivo.parcial"
gzip -t "$arquivo.parcial"
# Dump cortado no meio não tem esta linha final.
gzip -dc "$arquivo.parcial" | tail -5 | grep -q 'PostgreSQL database dump complete' || {
  rm -f "$arquivo.parcial"; echo "Backup incompleto: descartado."; exit 1; }
mv "$arquivo.parcial" "$arquivo"
find "$BACKUP_DIR" -name 'lojavirtual-*.sql.gz' -mtime +"$BACKUP_KEEP" -delete
echo "Backup: $arquivo"
