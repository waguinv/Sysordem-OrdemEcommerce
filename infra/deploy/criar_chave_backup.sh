#!/usr/bin/env bash
# Cria a chave que cifra os backups (SEC-001). Uma vez só: trocar a chave deixaria os backups antigos sem abrir.
# A chave não aparece na tela. Guarde uma cópia FORA do servidor (gerenciador de senhas do dono), longe dos backups.
# Uso: sudo ./criar_chave_backup.sh
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_CHAVE="${BACKUP_CHAVE:-$dir/backup.key}"

if [ -e "$BACKUP_CHAVE" ]; then
  echo "A chave já existe em $BACKUP_CHAVE. Nada foi alterado (trocar impediria abrir os backups antigos)."
  exit 1
fi
command -v gpg > /dev/null || { echo "Falta o programa gpg (sudo apt install gnupg). Nada foi alterado."; exit 1; }
command -v openssl > /dev/null || { echo "Falta o programa openssl. Nada foi alterado."; exit 1; }
umask 077
openssl rand -hex 32 > "$BACKUP_CHAVE"
chmod 600 "$BACKUP_CHAVE"
echo "Chave criada em $BACKUP_CHAVE (só o root lê). Os próximos backups saem cifrados."
echo "Guarde uma cópia fora do servidor: sem ela, um backup cifrado não abre."
