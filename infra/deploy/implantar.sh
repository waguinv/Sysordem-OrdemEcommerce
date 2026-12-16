#!/usr/bin/env bash
# Implanta ou atualiza o Ordem+ E-commerce a partir do código já baixado. Pode ser repetido; os dados ficam.
# Uso: sudo ./implantar.sh
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
raiz="$(cd "$dir/../.." && pwd)"
SITE_DIR="${SITE_DIR:-/var/www/lojavirtual}"
compose="$dir/compose.sh"
segredos="$dir/.env.producao"

[ -f "$segredos" ] || { echo "Falta $segredos (copie de .env.example)."; exit 1; }
if grep -q 'troque-por-um-valor-gerado' "$segredos"; then
  echo "O .env.producao ainda tem valores de exemplo. Nada foi alterado."; exit 1
fi
if [ "$(stat -c %a "$segredos")" != "600" ]; then
  echo "O .env.producao precisa ser legível só pelo root: sudo chmod 600 $segredos"; exit 1
fi

# O disco é compartilhado: encher o servidor derrubaria os outros sistemas também.
livre_gb="$(df -BG --output=avail / | tail -1 | tr -dc '0-9')"
if [ "$livre_gb" -lt "${DISCO_MINIMO_GB:-4}" ]; then
  echo "Só há ${livre_gb} GB livres no disco; o mínimo é ${DISCO_MINIMO_GB:-4} GB. Nada foi alterado."
  exit 1
fi

echo "== Compilando a API e o app web"
"$compose" build --quiet api web

# Página provisória + versao.json (o aviso de versão compara com o que está no ar).
novo="$(mktemp -d)"
trap 'rm -rf "$novo"' EXIT
cp -a "$dir/site/." "$novo/"
anterior="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("commit", ""))' \
  "$SITE_DIR/versao.json" 2> /dev/null || true)"
python3 - "$raiz" "$anterior" > "$novo/versao.json" <<'PY'
import json, subprocess, sys

raiz, anterior = sys.argv[1], sys.argv[2]


def git(*args):
    r = subprocess.run(["git", "-c", f"safe.directory={raiz}", "-C", raiz, *args], capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


_, atual = git("rev-parse", "HEAD")
mudancas = []
if anterior and atual and git("merge-base", "--is-ancestor", anterior, atual)[0] == 0:
    mudancas = git("log", "--no-merges", "--format=%s", f"{anterior}..{atual}")[1].splitlines()
if not mudancas:
    mudancas = [git("log", "-1", "--format=%s")[1]]
print(json.dumps({"versao": atual[:7] or "desconhecida", "commit": atual,
                  "data": git("log", "-1", "--format=%cI")[1],
                  "mudancas": [m for m in mudancas if m][:15]}, ensure_ascii=False))
PY

echo "== Banco, Redis e armazenamento"
"$compose" up -d --wait postgres redis storage
tem_tabelas="$("$compose" exec -T postgres psql -U lojavirtual -d lojavirtual -Atc \
  "select count(*) from information_schema.tables where table_name='alembic_version'")"
if [ "$tem_tabelas" = "1" ]; then
  echo "== Backup antes de migrar"
  "$dir/backup.sh"
fi

echo "== Migrações"
"$compose" run --rm --no-deps migrate
"$compose" run --rm --no-deps storage-init

echo "== API, rotinas e app web"
"$compose" up -d --wait api worker web

# A página e o versao.json só mudam depois de a API nova responder.
echo "== Página e versão"
chmod -R a+rX "$novo"
mkdir -p "$(dirname "$SITE_DIR")"
rm -rf "$SITE_DIR.novo" "$SITE_DIR.antigo"
cp -a "$novo" "$SITE_DIR.novo"
if [ -e "$SITE_DIR" ]; then mv "$SITE_DIR" "$SITE_DIR.antigo"; fi
mv "$SITE_DIR.novo" "$SITE_DIR"
rm -rf "$SITE_DIR.antigo"

echo "Implantado: $(git -c safe.directory="$raiz" -C "$raiz" log -1 --format='%h %s' 2>/dev/null || echo 'versão desconhecida')"
