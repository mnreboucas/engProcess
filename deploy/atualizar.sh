#!/usr/bin/env bash
# Atualização da aplicação (Seção 18, item 8): backup, git pull, dependências, migrações e
# reinício. Uso: sudo /opt/plataforma/deploy/atualizar.sh
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/plataforma}"
APP_USUARIO="${APP_USUARIO:-plataforma}"
SERVICO="${SERVICO:-plataforma}"

log() { echo "[atualizar] $(date '+%Y-%m-%d %H:%M:%S') $*"; }

[[ $(id -u) -eq 0 ]] || { echo "Rode como root (sudo)."; exit 1; }

log "backup antes de atualizar"
"$APP_DIR/deploy/backup.sh"

antes="$(sudo -u "$APP_USUARIO" git -C "$APP_DIR" rev-parse --short HEAD)"
sudo -u "$APP_USUARIO" git -C "$APP_DIR" pull --ff-only
depois="$(sudo -u "$APP_USUARIO" git -C "$APP_DIR" rev-parse --short HEAD)"
log "código: $antes → $depois"

sudo -u "$APP_USUARIO" "$APP_DIR/venv/bin/pip" install --quiet --upgrade -e "$APP_DIR"
"$APP_DIR/deploy/flask.sh" db upgrade
systemctl restart "$SERVICO"
log "serviço reiniciado; conferindo /saude"
curl -fsS --retry 10 --retry-all-errors --retry-delay 1 \
    --unix-socket /run/plataforma/gunicorn.sock http://localhost/saude
echo
log "atualização concluída"
