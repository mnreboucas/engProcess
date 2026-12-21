#!/usr/bin/env bash
# Backup diário (Seção 18, item 7): banco SQLite (cópia consistente com a aplicação no ar) e
# pasta de PDFs emitidos, compactados num .tar.gz com manifesto e SHA-256, enviados ao
# OCI Object Storage. Mantém RETENCAO_DIAS dias, localmente e no bucket.
#
# Uso: sudo /opt/plataforma/deploy/backup.sh        (o cron roda todo dia)
# Configuração: /etc/plataforma/backup.env (ver deploy/backup.env.exemplo).
set -euo pipefail
umask 077

BACKUP_ENV="${BACKUP_ENV:-/etc/plataforma/backup.env}"
# shellcheck source=/dev/null
[[ -r "$BACKUP_ENV" ]] && . "$BACKUP_ENV"

DADOS_DIR="${DADOS_DIR:-/var/lib/plataforma}"
BANCO="${BANCO:-$DADOS_DIR/engprocess.db}"
PDFS_DIR="${PDFS_DIR:-$DADOS_DIR/pdfs}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/plataforma}"
RETENCAO_DIAS="${RETENCAO_DIAS:-30}"
OCI_BUCKET="${OCI_BUCKET:-}"
OCI_PREFIXO="${OCI_PREFIXO:-backups/}"
OCI_CLI="${OCI_CLI:-oci}"
read -r -a OCI_EXTRA <<< "${OCI_ARGS:-}"
PYTHON="${PYTHON:-python3}"

log() { echo "[backup] $(date '+%Y-%m-%d %H:%M:%S') $*"; }
falha() { log "ERRO: $*"; exit 1; }

[[ -f "$BANCO" ]] || falha "banco não encontrado: $BANCO"
mkdir -p "$BACKUP_DIR"
exec 9> "$BACKUP_DIR/.lock"
flock -n 9 || falha "outro backup está em andamento"

carimbo="$(date -u +%Y%m%d-%H%M%S)"
nome="plataforma-$carimbo.tar.gz"
trabalho="$(mktemp -d)"
trap 'rm -rf "$trabalho"' EXIT
mkdir -p "$trabalho/plataforma"

# 1. Cópia consistente do banco (API de backup online do SQLite: não precisa parar a app).
log "copiando o banco $BANCO"
if command -v sqlite3 > /dev/null; then
    sqlite3 "$BANCO" ".backup '$trabalho/plataforma/engprocess.db'"
else
    "$PYTHON" - "$BANCO" "$trabalho/plataforma/engprocess.db" <<'PY'
import sqlite3, sys
origem, destino = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
with destino:
    origem.backup(destino)
PY
fi
integridade="$("$PYTHON" - "$trabalho/plataforma/engprocess.db" <<'PY'
import sqlite3, sys
print(sqlite3.connect(sys.argv[1]).execute("PRAGMA integrity_check").fetchone()[0])
PY
)"
[[ "$integridade" == "ok" ]] || falha "a cópia do banco não passou no integrity_check: $integridade"

# 2. PDFs emitidos (arquivos oficiais, nunca regenerados).
if [[ -d "$PDFS_DIR" ]]; then
    cp -a "$PDFS_DIR" "$trabalho/plataforma/pdfs"
else
    mkdir "$trabalho/plataforma/pdfs"
fi
qtd_pdfs="$(find "$trabalho/plataforma/pdfs" -type f -name '*.pdf' | wc -l)"

# 3. Manifesto: o restaurar.sh confere o banco por ele.
{
    echo "backup=$nome"
    echo "data_utc=$carimbo"
    echo "host=$(hostname)"
    echo "banco_sha256=$(sha256sum "$trabalho/plataforma/engprocess.db" | cut -d' ' -f1)"
    echo "pdfs=$qtd_pdfs"
    # root lendo um checkout do usuário plataforma: o git exige safe.directory.
    app_dir="${APP_DIR:-/opt/plataforma}"
    if revisao="$(git -c safe.directory="$app_dir" -C "$app_dir" rev-parse HEAD 2> /dev/null)"; then
        echo "codigo=$revisao"
    fi
} > "$trabalho/plataforma/MANIFESTO.txt"

tar -C "$trabalho" -czf "$BACKUP_DIR/$nome" plataforma
(cd "$BACKUP_DIR" && sha256sum "$nome" > "$nome.sha256")
log "gerado $BACKUP_DIR/$nome ($(du -h "$BACKUP_DIR/$nome" | cut -f1), $qtd_pdfs PDF(s))"

# 4. Envio ao OCI Object Storage.
if [[ -n "$OCI_BUCKET" ]]; then
    for arquivo in "$nome" "$nome.sha256"; do
        "$OCI_CLI" os object put "${OCI_EXTRA[@]}" --bucket-name "$OCI_BUCKET" \
            --name "$OCI_PREFIXO$arquivo" --file "$BACKUP_DIR/$arquivo" --force > /dev/null \
            || falha "envio ao bucket $OCI_BUCKET falhou ($arquivo)"
    done
    log "enviado para oci://$OCI_BUCKET/$OCI_PREFIXO$nome"
else
    log "AVISO: OCI_BUCKET vazio; o backup ficou só nesta VM"
fi

# 5. Retenção: apaga cópias mais velhas que RETENCAO_DIAS (pela data no nome).
limite="$(date -u -d "-$RETENCAO_DIAS days" +%Y%m%d-%H%M%S)"
for arquivo in "$BACKUP_DIR"/plataforma-*.tar.gz; do
    [[ -e "$arquivo" ]] || continue
    base="$(basename "$arquivo" .tar.gz)"
    if [[ "${base#plataforma-}" < "$limite" ]]; then
        rm -f "$arquivo" "$arquivo.sha256"
        log "removido (local) $(basename "$arquivo")"
    fi
done
if [[ -n "$OCI_BUCKET" ]]; then
    "$OCI_CLI" os object list "${OCI_EXTRA[@]}" --bucket-name "$OCI_BUCKET" \
        --prefix "${OCI_PREFIXO}plataforma-" --all > "$trabalho/lista.json" \
        || falha "não foi possível listar o bucket para a retenção"
    "$PYTHON" - "$trabalho/lista.json" "$OCI_PREFIXO" "$limite" <<'PY' > "$trabalho/apagar.txt"
import json, sys
lista, prefixo, limite = sys.argv[1:4]
for objeto in json.load(open(lista)).get("data", []):
    nome = objeto["name"]
    carimbo = nome[len(prefixo) + len("plataforma-"):][:15]
    if carimbo < limite:
        print(nome)
PY
    while read -r objeto; do
        [[ -n "$objeto" ]] || continue
        "$OCI_CLI" os object delete "${OCI_EXTRA[@]}" --bucket-name "$OCI_BUCKET" \
            --object-name "$objeto" --force > /dev/null
        log "removido (bucket) $objeto"
    done < "$trabalho/apagar.txt"
fi
log "concluído"
