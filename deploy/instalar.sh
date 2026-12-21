#!/usr/bin/env bash
# Instalação numa VM Ubuntu 24.04 da Oracle Cloud (Seção 18, itens 1 a 5 e 7).
# Idempotente: pode rodar de novo para completar ou corrigir uma instalação.
#
# Uso (como root):
#   DOMINIO=plataforma.exemplo.duckdns.org ./instalar.sh
# Variáveis opcionais: REPO_URL, BRANCH (padrão main), INSTALAR_OCI_CLI=0 para pular o OCI CLI.
# Depois: certbot (HTTPS), criar-admin e configurar o backup (ver README, "Deploy").
set -euo pipefail

DOMINIO="${DOMINIO:?defina DOMINIO, ex.: DOMINIO=plataforma.exemplo.duckdns.org}"
REPO_URL="${REPO_URL:-https://github.com/mnreboucas/engProcess.git}"
BRANCH="${BRANCH:-main}"
INSTALAR_OCI_CLI="${INSTALAR_OCI_CLI:-1}"
APP_DIR=/opt/plataforma
DADOS_DIR=/var/lib/plataforma
CONF_DIR=/etc/plataforma
USUARIO=plataforma

log() { echo; echo "==> $*"; }
[[ $(id -u) -eq 0 ]] || { echo "Rode como root (sudo)."; exit 1; }
cd /  # os comandos com sudo -u não herdam um cwd inacessível

log "1/9 pacotes do sistema"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3.12-venv python3-pip git curl sqlite3 nginx certbot \
    python3-certbot-nginx netfilter-persistent iptables-persistent \
    libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 fonts-dejavu

log "2/9 firewall da VM (as imagens Ubuntu da Oracle bloqueiam tudo menos a porta 22)"
for porta in 80 443; do
    if ! iptables -C INPUT -p tcp -m state --state NEW --dport "$porta" -j ACCEPT 2> /dev/null; then
        linha="$(iptables -L INPUT --line-numbers -n | awk '$2 == "REJECT" {print $1; exit}')"
        if [[ -n "$linha" ]]; then
            iptables -I INPUT "$linha" -p tcp -m state --state NEW --dport "$porta" -j ACCEPT
        else
            iptables -A INPUT -p tcp -m state --state NEW --dport "$porta" -j ACCEPT
        fi
    fi
done
netfilter-persistent save
echo "Lembrete: libere também 80 e 443 na Security List da VCN (console da Oracle)."

log "3/9 usuário e pastas"
id "$USUARIO" > /dev/null 2>&1 \
    || useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$USUARIO"
usermod -aG "$USUARIO" www-data  # nginx acessa o socket do gunicorn
install -d -m 700 -o "$USUARIO" -g "$USUARIO" "$DADOS_DIR" "$DADOS_DIR/pdfs"
install -d -m 750 -o root -g "$USUARIO" "$CONF_DIR"
install -d -m 700 -o root -g root /var/backups/plataforma

log "4/9 código em $APP_DIR"
if [[ ! -d "$APP_DIR/.git" ]]; then
    install -d -m 755 -o "$USUARIO" -g "$USUARIO" "$APP_DIR"
    sudo -u "$USUARIO" git clone --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
chown -R "$USUARIO:$USUARIO" "$APP_DIR"
chmod 755 "$APP_DIR"

log "5/9 virtualenv e dependências"
[[ -x "$APP_DIR/venv/bin/python" ]] || sudo -u "$USUARIO" python3 -m venv "$APP_DIR/venv"
sudo -u "$USUARIO" "$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
sudo -u "$USUARIO" "$APP_DIR/venv/bin/pip" install --quiet -e "$APP_DIR"  # editável: roda do checkout

log "6/9 configuração em $CONF_DIR"
if [[ ! -f "$CONF_DIR/plataforma.env" ]]; then
    chave="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
    sed "s/^SECRET_KEY=.*/SECRET_KEY=$chave/" "$APP_DIR/deploy/plataforma.env.exemplo" \
        > "$CONF_DIR/plataforma.env"
    echo "Gerado $CONF_DIR/plataforma.env com SECRET_KEY nova (guarde uma cópia fora da VM)."
fi
chown root:"$USUARIO" "$CONF_DIR/plataforma.env"
chmod 640 "$CONF_DIR/plataforma.env"
[[ -f "$CONF_DIR/backup.env" ]] \
    || install -m 600 "$APP_DIR/deploy/backup.env.exemplo" "$CONF_DIR/backup.env"

log "7/9 banco de dados (migrações)"
"$APP_DIR/deploy/flask.sh" db upgrade

log "8/9 gunicorn (systemd) e nginx"
install -m 644 "$APP_DIR/deploy/gunicorn.service" /etc/systemd/system/plataforma.service
systemctl daemon-reload
systemctl enable plataforma
systemctl restart plataforma
sed "s/DOMINIO/$DOMINIO/g" "$APP_DIR/deploy/nginx.conf" > /etc/nginx/sites-available/plataforma
ln -sf /etc/nginx/sites-available/plataforma /etc/nginx/sites-enabled/plataforma
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

log "9/9 backup diário e OCI CLI"
install -m 644 "$APP_DIR/deploy/backup.cron" /etc/cron.d/plataforma-backup
if [[ "$INSTALAR_OCI_CLI" == "1" && ! -x /opt/oci-cli/bin/oci ]]; then
    python3 -m venv /opt/oci-cli
    /opt/oci-cli/bin/pip install --quiet oci-cli
    ln -sf /opt/oci-cli/bin/oci /usr/local/bin/oci
fi

curl -fsS --retry 10 --retry-all-errors --retry-delay 1 \
    --unix-socket /run/plataforma/gunicorn.sock http://localhost/saude
echo
cat << FIM

Instalação concluída. Próximos passos:
  1. HTTPS:   certbot --nginx -d $DOMINIO --redirect -m SEU-EMAIL --agree-tos -n
  2. Admin:   $APP_DIR/deploy/flask.sh criar-admin
  3. Backup:  ajuste $CONF_DIR/backup.env (OCI_BUCKET, OCI_ARGS) e teste com
              $APP_DIR/deploy/backup.sh
  4. Monitor: aponte um monitor externo (ex.: UptimeRobot) para https://$DOMINIO/saude
FIM
