#!/usr/bin/env bash
# Restauração do backup (Seção 18, item 7). Testado: ver README, "Como restaurar o backup".
#
# Uso (como root):
#   restaurar.sh --ultimo                       # backup mais recente do bucket OCI
#   restaurar.sh oci:plataforma-20261221-021700.tar.gz
#   restaurar.sh /var/backups/plataforma/plataforma-20261221-021700.tar.gz
#
# Passos: obtém o arquivo, confere o SHA-256, o manifesto e o integrity_check do banco, para a
# aplicação, guarda os dados atuais em <DADOS_DIR>.antes-<data>, copia banco e PDFs, aplica as
# migrações (flask db upgrade), sobe a aplicação e confere o /saude.
set -euo pipefail
umask 077

BACKUP_ENV="${BACKUP_ENV:-/etc/plataforma/backup.env}"
# shellcheck source=/dev/null
[[ -r "$BACKUP_ENV" ]] && . "$BACKUP_ENV"

DADOS_DIR="${DADOS_DIR:-/var/lib/plataforma}"
APP_DIR="${APP_DIR:-/opt/plataforma}"
APP_USUARIO="${APP_USUARIO:-plataforma}"
SERVICO="${SERVICO:-plataforma}"
SEM_SERVICO="${SEM_SERVICO:-0}"   # 1: não para/sobe o systemd (testes)
FLASK_CMD="${FLASK_CMD:-$APP_DIR/deploy/flask.sh}"
SAUDE_CMD="${SAUDE_CMD:-curl -fsS --retry 10 --retry-all-errors --retry-delay 1 --unix-socket /run/plataforma/gunicorn.sock http://localhost/saude}"
OCI_BUCKET="${OCI_BUCKET:-}"
OCI_PREFIXO="${OCI_PREFIXO:-backups/}"
OCI_CLI="${OCI_CLI:-oci}"
read -r -a OCI_EXTRA <<< "${OCI_ARGS:-}"
PYTHON="${PYTHON:-python3}"

log() { echo "[restaurar] $(date '+%Y-%m-%d %H:%M:%S') $*"; }
falha() { log "ERRO: $*"; exit 1; }

[[ $# -eq 1 ]] || { sed -n '4,8p' "$0"; exit 2; }
origem="$1"
trabalho="$(mktemp -d)"
trap 'rm -rf "$trabalho"' EXIT

baixar() {  # baixar <nome do objeto sem prefixo>
    [[ -n "$OCI_BUCKET" ]] || falha "OCI_BUCKET não configurado em $BACKUP_ENV"
    for arquivo in "$1" "$1.sha256"; do
        "$OCI_CLI" os object get "${OCI_EXTRA[@]}" --bucket-name "$OCI_BUCKET" \
            --name "$OCI_PREFIXO$arquivo" --file "$trabalho/$arquivo" > /dev/null \
            || falha "não foi possível baixar $OCI_PREFIXO$arquivo do bucket $OCI_BUCKET"
    done
    echo "$trabalho/$1"
}

# 1. Obter o arquivo.
case "$origem" in
    --ultimo)
        [[ -n "$OCI_BUCKET" ]] || falha "OCI_BUCKET não configurado em $BACKUP_ENV"
        "$OCI_CLI" os object list "${OCI_EXTRA[@]}" --bucket-name "$OCI_BUCKET" \
            --prefix "${OCI_PREFIXO}plataforma-" --all > "$trabalho/lista.json"
        ultimo="$("$PYTHON" - "$trabalho/lista.json" "$OCI_PREFIXO" <<'PY'
import json, sys
nomes = [o["name"] for o in json.load(open(sys.argv[1])).get("data", [])]
nomes = sorted(n for n in nomes if n.endswith(".tar.gz"))
print(nomes[-1][len(sys.argv[2]):] if nomes else "")
PY
)"
        [[ -n "$ultimo" ]] || falha "nenhum backup no bucket $OCI_BUCKET"
        log "backup mais recente: $ultimo"
        arquivo="$(baixar "$ultimo")"
        ;;
    oci:*) arquivo="$(baixar "${origem#oci:}")" ;;
    *)
        [[ -f "$origem" ]] || falha "arquivo não encontrado: $origem"
        arquivo="$origem"
        ;;
esac

# 2. Conferências antes de tocar nos dados atuais.
if [[ -f "$arquivo.sha256" ]]; then
    (cd "$(dirname "$arquivo")" && sha256sum -c --quiet "$(basename "$arquivo").sha256") \
        || falha "SHA-256 do arquivo não confere: arquivo corrompido"
    log "SHA-256 do arquivo conferido"
else
    log "AVISO: sem $arquivo.sha256; conferindo só o manifesto"
fi
tar -C "$trabalho" -xzf "$arquivo"
extraido="$trabalho/plataforma"
[[ -f "$extraido/engprocess.db" && -f "$extraido/MANIFESTO.txt" ]] \
    || falha "arquivo não é um backup da plataforma (falta banco ou manifesto)"
esperado="$(sed -n 's/^banco_sha256=//p' "$extraido/MANIFESTO.txt")"
obtido="$(sha256sum "$extraido/engprocess.db" | cut -d' ' -f1)"
[[ "$esperado" == "$obtido" ]] || falha "SHA-256 do banco não confere com o manifesto"
integridade="$("$PYTHON" - "$extraido/engprocess.db" <<'PY'
import sqlite3, sys
print(sqlite3.connect(sys.argv[1]).execute("PRAGMA integrity_check").fetchone()[0])
PY
)"
[[ "$integridade" == "ok" ]] || falha "banco do backup falhou no integrity_check: $integridade"
log "manifesto e integridade do banco conferidos:"
sed 's/^/    /' "$extraido/MANIFESTO.txt"

# 3. Parar a aplicação e guardar os dados atuais.
if [[ "$SEM_SERVICO" != "1" ]]; then
    systemctl stop "$SERVICO"
    log "serviço $SERVICO parado"
fi
mkdir -p "$DADOS_DIR"
if [[ -n "$(ls -A "$DADOS_DIR")" ]]; then
    guardado="$DADOS_DIR.antes-$(date +%Y%m%d-%H%M%S)"
    cp -a "$DADOS_DIR" "$guardado"
    find "$DADOS_DIR" -mindepth 1 -delete
    log "dados anteriores guardados em $guardado"
fi

# 4. Copiar banco e PDFs.
cp -a "$extraido/engprocess.db" "$DADOS_DIR/engprocess.db"
cp -a "$extraido/pdfs" "$DADOS_DIR/pdfs"
if [[ $(id -u) -eq 0 ]] && id "$APP_USUARIO" > /dev/null 2>&1; then
    chown -R "$APP_USUARIO:$APP_USUARIO" "$DADOS_DIR"
    chmod 700 "$DADOS_DIR"
fi
log "banco e $(find "$DADOS_DIR/pdfs" -type f -name '*.pdf' | wc -l) PDF(s) copiados para $DADOS_DIR"

# 5. Migrações (o backup pode ser de uma versão anterior do código).
# shellcheck disable=SC2086  # FLASK_CMD pode ter argumentos
$FLASK_CMD db upgrade
log "migrações aplicadas"

# 6. Subir e conferir.
if [[ "$SEM_SERVICO" != "1" ]]; then
    systemctl start "$SERVICO"
    log "serviço $SERVICO iniciado"
fi
# shellcheck disable=SC2086
if ! saude="$($SAUDE_CMD)"; then
    falha "/saude não respondeu depois da restauração; veja: journalctl -u $SERVICO -n 100"
fi
log "/saude: $saude"
log "restauração concluída"
