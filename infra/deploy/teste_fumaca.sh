#!/usr/bin/env bash
# Confere o sistema implantado passando pelo nginx em HTTP local (ensaio do CI ou antes do certbot).
# Uso: sudo env SMOKE_PASSWORD=... DOCS_SENHA=... ./teste_fumaca.sh <e-mail de um usuário já criado>
# Atenção: cria uma empresa de teste para esse usuário e erra senhas de propósito em contas inexistentes,
# para testar o limite de login. Rode no servidor real só antes de abrir para clientes.
set -uo pipefail
EMAIL="${1:?informe o e-mail do usuário}"
if [ -z "${SMOKE_PASSWORD:-}" ]; then echo "FALHA defina SMOKE_PASSWORD e repasse pelo sudo (sudo env ...)."; exit 2; fi
HOST="${SMOKE_HOST:-lojavirtual.sysordemsistemas.com.br}"
BASE="http://127.0.0.1"
API="$BASE/api/v1"
CSRF="X-Requested-With: sysordem"
falhas=0

ok() { echo "OK    $1"; }
falha() { echo "FALHA $1"; falhas=$((falhas + 1)); [ "${GITHUB_ACTIONS:-}" = "true" ] && echo "::error title=teste de fumaça::$1"; return 0; }
confere() { if [ "$2" = "$3" ]; then ok "$1"; else falha "$1 (esperado $3, veio $2)"; fi; }
tem() { if printf '%s' "$2" | grep -qi -- "$3"; then ok "$1"; else falha "$1 (não encontrei: $3)"; fi; }
nao_tem() { if printf '%s' "$2" | grep -qi -- "$3"; then falha "$1 (encontrei: $3)"; else ok "$1"; fi; }

req() { curl -s --max-time 30 -H "Host: $HOST" "$@"; }
codigo() { req -o /dev/null -w '%{http_code}' "$@"; }
login_json() { printf '{"email":"%s","password":"%s"}' "$1" "$2"; }
post_login() { codigo -H 'Content-Type: application/json' -H "$CSRF" -d "$(login_json "$1" "$2")" "${@:3}" "$API/auth/login"; }

echo "--- página e versão"
pagina="$(req "$BASE/")"
tem "página inicial" "$pagina" "Ordem+ E-commerce"
tem "qualquer endereço cai na página" "$(req "$BASE/configuracoes/frete")" "Ordem+ E-commerce"
cabecalho="$(req -D - -o /dev/null "$BASE/")"
tem "CSP" "$cabecalho" "content-security-policy: default-src 'self'"
tem "nosniff" "$cabecalho" "x-content-type-options: nosniff"
nao_tem "site não revela versão do nginx" "$cabecalho" "server: nginx/"
versao="$(req "$BASE/versao.json")"
tem "versao.json com o commit" "$versao" '"commit": "[0-9a-f]\{40\}"'
tem "versao.json sem cache" "$(req -D - -o /dev/null "$BASE/versao.json")" "cache-control: no-cache"

echo "--- documentação"
confere "documentação pede senha" "$(codigo "$BASE/docs")" 401
if [ -n "${DOCS_SENHA:-}" ]; then
  confere "documentação abre com a senha" "$(codigo -u "ordem:$DOCS_SENHA" "$BASE/docs")" 200
fi

echo "--- portas"
portas="$(ss -ltn | awk 'NR>1 {print $4}')"
nao_tem "banco sem porta publicada" "$portas" ":5432"
nao_tem "Redis sem porta publicada" "$portas" ":6379"
nao_tem "armazenamento sem porta publicada" "$portas" ":8333"
tem "API só em 127.0.0.1" "$portas" "127.0.0.1:${PORTA_API:-8021}"

echo "--- login e empresa"
confere "API exige login" "$(codigo "$API/me")" 401
confere "login sem o cabeçalho CSRF é recusado" \
  "$(codigo -H 'Content-Type: application/json' -d "$(login_json "$EMAIL" "$SMOKE_PASSWORD")" "$API/auth/login")" 403
resposta="$(req -D - -H 'Content-Type: application/json' -H "$CSRF" -d "$(login_json "$EMAIL" "$SMOKE_PASSWORD")" "$API/auth/login")"
tem "login responde" "$resposta" '"user"'
tem "cookie protegido" "$resposta" "httponly"
tem "cookie Secure" "$resposta" "; secure"
cookie="$(printf '%s' "$resposta" | tr -d '\r' | grep -i '^set-cookie: __Host-sysordem_sessao=' | sed -E 's/^[^:]+: ([^;]+);.*/\1/')"
confere "sessão dá acesso" "$(codigo -H "Cookie: $cookie" "$API/me")" 200
slug="fumaca-$(date +%s)"
confere "cria empresa" "$(codigo -H "Cookie: $cookie" -H "$CSRF" -H 'Content-Type: application/json' \
  -d "{\"name\":\"Loja Fumaça\",\"slug\":\"$slug\"}" "$API/tenants")" 201
confere "empresa ativa" "$(codigo -H "Cookie: $cookie" "$API/tenant")" 200

echo "--- limite de login e IP real"
# Limite por IP: 20 tentativas na janela. O login acima já contou uma; mais 19 erros chegam a 20.
for i in $(seq 1 19); do
  # Conta e IP falso diferentes a cada vez: se o nginx repassasse o IP falso, o limite por IP nunca chegaria.
  codigo_i="$(post_login "alvo-$i-$RANDOM@exemplo.com.br" senha-errada-123 -H "X-Forwarded-For: 203.0.113.$i")"
  [ "$codigo_i" = 401 ] || falha "erro $i com IP falsificado (esperado 401, veio $codigo_i)"
done
confere "falsificar o IP não escapa do limite" \
  "$(post_login "alvo-final@exemplo.com.br" senha-errada-123 -H 'X-Forwarded-For: 203.0.113.99')" 429
confere "outro IP real não é bloqueado" "$(post_login "alvo-final@exemplo.com.br" senha-errada-123 --interface 127.0.0.2)" 401

if [ "$falhas" -gt 0 ]; then echo "$falhas verificação(ões) falharam."; exit 1; fi
echo "Tudo certo."
