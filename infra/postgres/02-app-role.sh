#!/bin/sh
# Papel da API (ADR-0016): sem superusuário e sem BYPASSRLS, para o RLS valer.
# As tabelas e os privilégios vêm das migrações; aqui só o login e a senha.
psql -v ON_ERROR_STOP=1 -v pw="$APP_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE sysordem_app LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS;
SQL
