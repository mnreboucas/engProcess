#!/usr/bin/env bash
# Roda um comando `flask` da aplicação como o usuário `plataforma`, com o ambiente de produção.
# Uso: sudo /opt/plataforma/deploy/flask.sh db upgrade
#      sudo /opt/plataforma/deploy/flask.sh criar-admin
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/plataforma}"
APP_ENV_FILE="${APP_ENV_FILE:-/etc/plataforma/plataforma.env}"
APP_USUARIO="${APP_USUARIO:-plataforma}"
VENV_DIR="${VENV_DIR:-$APP_DIR/venv}"

# shellcheck disable=SC2016  # o bash -c interno expande $0 e $1 (os argumentos seguintes)
comando=(env -C "$APP_DIR" bash -c 'set -a; . "$0"; set +a; exec "$1/bin/flask" "${@:2}"' \
    "$APP_ENV_FILE" "$VENV_DIR" "$@")
if [[ $(id -un) == "$APP_USUARIO" ]]; then
    exec "${comando[@]}"
fi
exec sudo -u "$APP_USUARIO" "${comando[@]}"
