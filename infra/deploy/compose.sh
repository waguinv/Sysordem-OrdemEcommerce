#!/usr/bin/env bash
# Atalho para o docker compose de produção. Ex.: sudo ./compose.sh logs --tail 50 api
# Gera .env.api só com as linhas API_* do .env.producao: a API nunca recebe a senha do dono do banco.
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
segredos="$dir/.env.producao"
[ -f "$segredos" ] || { echo "Falta $segredos (copie de .env.example)."; exit 1; }
(
  umask 077
  grep -E '^API_[A-Z0-9_]+=' "$segredos" > "$dir/.env.api.novo" || true
  mv "$dir/.env.api.novo" "$dir/.env.api"
)
exec docker compose --env-file "$segredos" -f "$dir/docker-compose.yml" "$@"
