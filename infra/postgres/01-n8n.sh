#!/bin/sh
# Cria banco e usuário próprios do n8n no Postgres local, separados do banco da aplicação.
# Sem "set -eu": o entrypoint do Postgres pode carregar este arquivo com "source".
psql -v ON_ERROR_STOP=1 -v pw="$N8N_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE USER n8n WITH PASSWORD :'pw';
CREATE DATABASE n8n OWNER n8n;
SQL
