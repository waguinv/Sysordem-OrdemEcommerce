#!/usr/bin/env bash
# Cópia do banco, com conferência e CIFRADA (SEC-001). Guarda BACKUP_KEEP dias. Copie também para FORA do servidor,
# junto com a chave (em outro lugar): sem ela, o backup cifrado não pode ser aberto.
# A chave fica em infra/deploy/backup.key (fora do Git; crie com criar_chave_backup.sh). Sem chave, o backup sai sem
# cifra e com aviso, para nunca deixar de existir.
# Não inclui as imagens da marca (armazenamento); elas podem ser enviadas de novo pela loja.
# Agendamento sugerido no cron do root: 0 3 * * * /opt/lojavirtual/infra/deploy/backup.sh
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/lojavirtual}"
BACKUP_KEEP="${BACKUP_KEEP:-14}"
BACKUP_CHAVE="${BACKUP_CHAVE:-$dir/backup.key}"

umask 077
mkdir -p "$BACKUP_DIR"
base="$BACKUP_DIR/lojavirtual-$(date +%Y%m%d-%H%M%S).sql.gz"

cifrar() { gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-file "$BACKUP_CHAVE" \
  --symmetric --cipher-algo AES256 --output - ; }
abrir() { gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$BACKUP_CHAVE" --decrypt "$1"; }

if [ -s "$BACKUP_CHAVE" ] && command -v gpg > /dev/null; then
  arquivo="$base.gpg"
  "$dir/compose.sh" exec -T postgres pg_dump -U lojavirtual -d lojavirtual --clean --if-exists | gzip | cifrar \
    > "$arquivo.parcial"
  ler() { abrir "$arquivo.parcial"; }
else
  arquivo="$base"
  echo "ATENÇÃO: backup SEM cifra (falta a chave $BACKUP_CHAVE ou o gpg). Crie com: sudo ./criar_chave_backup.sh"
  "$dir/compose.sh" exec -T postgres pg_dump -U lojavirtual -d lojavirtual --clean --if-exists | gzip \
    > "$arquivo.parcial"
  ler() { cat "$arquivo.parcial"; }
fi
# Confere: abre (e decifra), o gzip está inteiro e o dump não foi cortado no meio (falta a linha final).
ler | gzip -t
ler | gzip -dc | tail -5 | grep -q 'PostgreSQL database dump complete' || {
  rm -f "$arquivo.parcial"; echo "Backup incompleto: descartado."; exit 1; }
mv "$arquivo.parcial" "$arquivo"
find "$BACKUP_DIR" \( -name 'lojavirtual-*.sql.gz' -o -name 'lojavirtual-*.sql.gz.gpg' \) -mtime +"$BACKUP_KEEP" -delete
echo "Backup: $arquivo"
