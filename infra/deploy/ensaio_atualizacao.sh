#!/usr/bin/env bash
# Ensaio da atualização automática, sem servidor e sem GitHub: um repositório "origin" local, um GitHub
# falso (só a lista de execuções do CI) e uma implantação de mentira que só grava o versao.json.
# Roda no CI. Uso: bash infra/deploy/ensaio_atualizacao.sh
set -euo pipefail
script="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/atualizar_automatico.sh"
t="$(mktemp -d)"
trap 'kill "$pid_api" 2> /dev/null || true; rm -rf "$t"' EXIT
falhas=0
ok() { echo "OK    $1"; }
falha() { echo "FALHA $1"; falhas=$((falhas + 1)); }
confere() { if [ "$2" = "$3" ]; then ok "$1"; else falha "$1 (esperado $3, veio $2)"; fi; }

export GIT_AUTHOR_NAME=ensaio GIT_AUTHOR_EMAIL=ensaio@exemplo.com.br
export GIT_COMMITTER_NAME=ensaio GIT_COMMITTER_EMAIL=ensaio@exemplo.com.br

# --- repositórios: origin (GitHub), dev (quem faz push) e servidor (/opt/lojavirtual)
git init -q --bare -b main "$t/origin.git"
git clone -q "$t/origin.git" "$t/dev" 2> /dev/null
mkdir -p "$t/dev/infra/deploy"
cp "$script" "$t/dev/infra/deploy/atualizar_automatico.sh"
git -C "$t/dev" add -A && git -C "$t/dev" commit -qm "versão 1" && git -C "$t/dev" push -q origin main
git clone -q "$t/origin.git" "$t/servidor"
v1="$(git -C "$t/dev" rev-parse HEAD)"

# --- GitHub falso: devolve as execuções gravadas em runs/<sha>.json e anota o cabeçalho de autorização
mkdir -p "$t/runs"
cat > "$t/api.py" <<'PY'
import http.server, json, os, sys, urllib.parse

pasta = sys.argv[1]


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        sha = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("head_sha", [""])[0]
        with open(os.path.join(pasta, "autorizacao"), "w") as f:
            f.write(self.headers.get("Authorization", ""))
        arq = os.path.join(pasta, "runs", sha + ".json")
        runs = json.load(open(arq)) if os.path.exists(arq) else []
        corpo = json.dumps({"workflow_runs": runs}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *a):
        pass


s = http.server.HTTPServer(("127.0.0.1", 0), H)
open(os.path.join(pasta, "porta"), "w").write(str(s.server_port))
s.serve_forever()
PY
python3 "$t/api.py" "$t" &
pid_api=$!
for _ in $(seq 50); do [ -s "$t/porta" ] && break; sleep 0.1; done

# --- implantação de mentira: conta as chamadas e grava o versao.json com o commit baixado
cat > "$t/implantar.sh" <<EOF
#!/usr/bin/env bash
echo x >> "$t/implantacoes"
[ -e "$t/falhar" ] && exit 1
mkdir -p "$t/site"
printf '{"commit": "%s"}' "\$(git -C "$t/servidor" rev-parse HEAD)" > "$t/site/versao.json"
EOF
chmod +x "$t/implantar.sh"
# Uma linha de outro sistema antes da nossa (como grava o helper global do root): vale só a x-access-token.
printf 'https://waguinv:token-de-outro-sistema@github.com\nhttps://x-access-token:token-de-ensaio@github.com\n' \
  > "$t/credenciais"

rodar() {
  env LV_GITHUB_API="http://127.0.0.1:$(cat "$t/porta")" LV_REPO=waguinv/ensaio LV_LOCK="$t/trava" \
    LV_ESTADO="$t/estado/ultima" LV_IMPLANTAR="$t/implantar.sh" LV_CREDENCIAIS="$t/credenciais" \
    SITE_DIR="$t/site" bash "$t/servidor/infra/deploy/atualizar_automatico.sh"
}
implantacoes() { [ -e "$t/implantacoes" ] && wc -l < "$t/implantacoes" | tr -d ' ' || echo 0; }
novo_commit() {
  echo "$1" > "$t/dev/arquivo-$1.txt"
  git -C "$t/dev" add -A && git -C "$t/dev" commit -qm "$1" && git -C "$t/dev" push -q origin main
  git -C "$t/dev" rev-parse HEAD
}
runs() { printf '%s' "$2" > "$t/runs/$1.json"; }
OK_RUN='{"status": "completed", "conclusion": "success"}'

echo "--- primeira implantação (versão 1 com CI aprovado)"
runs "$v1" "[$OK_RUN, $OK_RUN]"
rodar > /dev/null
confere "implantou a versão 1" "$(implantacoes)" 1

echo "--- sem mudança"
saida="$(rodar)"
confere "não implanta de novo" "$(implantacoes)" 1
confere "não diz nada" "$saida" ""

echo "--- commit novo com CI pendente"
v2="$(novo_commit v2)"
saida="$(rodar)"
confere "não implanta sem CI" "$(implantacoes)" 1
confere "servidor continua na versão 1" "$(git -C "$t/servidor" rev-parse HEAD)" "$v1"
case "$saida" in *aguardando*) ok "avisa que aguarda o CI" ;; *) falha "aviso de CI pendente: $saida" ;; esac
runs "$v2" "[$OK_RUN, {\"status\": \"in_progress\", \"conclusion\": null}]"
rodar > /dev/null
confere "uma execução ainda rodando também espera" "$(implantacoes)" 1

echo "--- CI reprovado"
runs "$v2" "[$OK_RUN, {\"status\": \"completed\", \"conclusion\": \"failure\"}]"
saida="$(rodar)"
confere "não implanta versão reprovada" "$(implantacoes)" 1
case "$saida" in *reprovada*) ok "registra a reprovação" ;; *) falha "aviso de reprovação: $saida" ;; esac

echo "--- CI aprovado"
v3="$(novo_commit v3)"
runs "$v3" "[$OK_RUN, $OK_RUN, $OK_RUN]"
rodar > /dev/null
confere "implanta a versão aprovada" "$(implantacoes)" 2
confere "servidor avançou" "$(git -C "$t/servidor" rev-parse HEAD)" "$v3"
confere "token enviado ao GitHub" "$(cat "$t/autorizacao")" "Bearer token-de-ensaio"

echo "--- git pull feito à mão (código baixado, versão antiga no ar)"
v4="$(novo_commit v4)"
runs "$v4" "[$OK_RUN]"
git -C "$t/servidor" pull -q --ff-only
rodar > /dev/null
confere "implanta mesmo com o código já baixado" "$(implantacoes)" 3

echo "--- falha ao implantar"
v5="$(novo_commit v5)"
runs "$v5" "[$OK_RUN]"
touch "$t/falhar"
if rodar > /dev/null; then falha "falha deveria sair com erro"; else ok "falha sai com erro"; fi
confere "tentou uma vez" "$(implantacoes)" 4
rodar > /dev/null || true
confere "não tenta de novo sozinho" "$(implantacoes)" 4
rm -f "$t/falhar"

echo "--- servidor divergente do GitHub"
v6="$(novo_commit v6)"
runs "$v6" "[$OK_RUN]"
echo local > "$t/servidor/local.txt"
git -C "$t/servidor" add -A && git -C "$t/servidor" commit -qm "commit só no servidor"
local_head="$(git -C "$t/servidor" rev-parse HEAD)"
if rodar > /dev/null; then falha "divergência deveria sair com erro"; else ok "divergência sai com erro"; fi
confere "não implanta" "$(implantacoes)" 4
confere "não mexe no código do servidor" "$(git -C "$t/servidor" rev-parse HEAD)" "$local_head"

if [ "$falhas" -gt 0 ]; then echo "$falhas verificação(ões) falharam."; exit 1; fi
echo "Ensaio da atualização: tudo certo."
