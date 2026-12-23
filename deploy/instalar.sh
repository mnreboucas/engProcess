#!/usr/bin/env bash
# Instalação numa VM Ubuntu 24.04 ou 22.04, Oracle Cloud ou outro provedor (Seção 18).
# Idempotente: pode rodar de novo para completar ou corrigir uma instalação.
#
# Uso (como root):
#   DOMINIO=plataforma.exemplo.duckdns.org ./instalar.sh
# Variáveis opcionais: REPO_URL, BRANCH (padrão main), INSTALAR_OCI_CLI=0 para pular o OCI CLI,
# SERVIDOR_WEB=caddy|nginx (padrão: caddy se ele já está rodando; senão nginx).
# Depois: HTTPS (certbot no nginx; automático no Caddy), criar-admin e backup (README, "Deploy").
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

# Ubuntu 24.04 (recomendado) ou 22.04. No 22.04 o Python 3.12 vem do PPA deadsnakes.
# shellcheck source=/dev/null
. /etc/os-release
case "${VERSION_ID:-}" in
    24.04 | 22.04) ;;
    *) echo "Sistema não suportado: ${PRETTY_NAME:-desconhecido}. Use Ubuntu 24.04 ou 22.04."; exit 1 ;;
esac
PYTHON_APP=python3.12

# Servidor web: o Caddy, se já está rodando com /etc/caddy/Caddyfile (ou SERVIDOR_WEB=caddy);
# senão o nginx. Os dois não podem disputar as portas 80/443.
SERVIDOR_WEB="${SERVIDOR_WEB:-}"
if [[ -z "$SERVIDOR_WEB" ]]; then
    if pgrep -x caddy > /dev/null && [[ -f /etc/caddy/Caddyfile ]]; then
        SERVIDOR_WEB=caddy
    else
        SERVIDOR_WEB=nginx
    fi
fi
[[ "$SERVIDOR_WEB" == caddy || "$SERVIDOR_WEB" == nginx ]] \
    || { echo "SERVIDOR_WEB deve ser caddy ou nginx."; exit 1; }
echo "Servidor web: $SERVIDOR_WEB"

log "1/9 pacotes do sistema ($PRETTY_NAME)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
if ! apt-cache show python3.12-venv > /dev/null 2>&1; then
    echo "Python 3.12 não está nos repositórios do $PRETTY_NAME: adicionando o PPA deadsnakes."
    apt-get install -y -q software-properties-common
    add-apt-repository -y ppa:deadsnakes/ppa
    apt-get update -q
fi
pacotes=(python3.12 python3.12-venv python3-venv python3-pip git curl sqlite3
    libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b fonts-dejavu)
# Com o Caddy o HTTPS é automático: nginx e certbot não são instalados.
[[ "$SERVIDOR_WEB" == nginx ]] && pacotes+=(nginx certbot python3-certbot-nginx)
# Opcional para o WeasyPrint (subconjunto de fontes mais rápido); não existe no 22.04.
apt-cache show libharfbuzz-subset0 > /dev/null 2>&1 && pacotes+=(libharfbuzz-subset0)
apt-get install -y -q "${pacotes[@]}"

log "2/9 firewall da VM"
if command -v ufw > /dev/null && ufw status | grep -q "Status: active"; then
    ufw allow 80/tcp
    ufw allow 443/tcp
    echo "ufw ativo: portas 80 e 443 liberadas no ufw."
else
    # Imagens Ubuntu da Oracle: iptables bloqueando tudo menos a 22, salvo pelo netfilter-persistent.
    apt-get install -y -q netfilter-persistent iptables-persistent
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
fi
echo "Lembrete: libere também 80 e 443 no firewall do provedor (na Oracle, Security List da VCN)."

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
else
    # Nova execução: traz o código do branch pedido (os arquivos de deploy/ vêm daqui).
    chown -R "$USUARIO:$USUARIO" "$APP_DIR"
    sudo -u "$USUARIO" git -C "$APP_DIR" fetch --quiet origin "$BRANCH"
    sudo -u "$USUARIO" git -C "$APP_DIR" checkout --quiet -B "$BRANCH" "origin/$BRANCH"
    echo "Código atualizado: $(sudo -u "$USUARIO" git -C "$APP_DIR" log --oneline -1)"
fi
chown -R "$USUARIO:$USUARIO" "$APP_DIR"
chmod 755 "$APP_DIR"

log "5/9 virtualenv e dependências"
# Venv de outra versão do Python (ex.: 3.10 de uma tentativa anterior no 22.04) é recriada.
if [[ -x "$APP_DIR/venv/bin/python" ]] \
    && ! "$APP_DIR/venv/bin/python" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    rm -rf "$APP_DIR/venv"
fi
[[ -x "$APP_DIR/venv/bin/python" ]] || sudo -u "$USUARIO" "$PYTHON_APP" -m venv "$APP_DIR/venv"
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

log "8/9 gunicorn (systemd) e $SERVIDOR_WEB"
install -m 644 "$APP_DIR/deploy/gunicorn.service" /etc/systemd/system/plataforma.service
systemctl daemon-reload
systemctl enable plataforma
systemctl restart plataforma

if [[ "$SERVIDOR_WEB" == caddy ]]; then
    CADDYFILE=/etc/caddy/Caddyfile
    [[ -f "$CADDYFILE" ]] || { echo "Caddy sem $CADDYFILE: configure o site à mão (deploy/caddy.conf)."; exit 1; }
    # Uma instalação anterior com nginx deixa este site; ele não é usado com o Caddy.
    rm -f /etc/nginx/sites-enabled/plataforma
    sed "s/DOMINIO/$DOMINIO/g" "$APP_DIR/deploy/caddy.conf" > /etc/caddy/plataforma.caddy
    chmod 644 /etc/caddy/plataforma.caddy
    if ! grep -qx 'import /etc/caddy/plataforma.caddy' "$CADDYFILE"; then
        copia="$CADDYFILE.antes-plataforma-$(date +%Y%m%d-%H%M%S)"
        cp -a "$CADDYFILE" "$copia"
        printf '\n# engProcess (deploy/instalar.sh)\nimport /etc/caddy/plataforma.caddy\n' >> "$CADDYFILE"
        echo "Acrescentado 'import /etc/caddy/plataforma.caddy' ao $CADDYFILE (cópia em $copia)."
    fi
    if ! caddy validate --config "$CADDYFILE" --adapter caddyfile > /dev/null 2>&1; then
        caddy validate --config "$CADDYFILE" --adapter caddyfile || true
        [[ -n "${copia:-}" ]] && cp -a "$copia" "$CADDYFILE" && echo "Caddyfile original restaurado."
        echo "A configuração do Caddy não validou; nada foi recarregado."
        exit 1
    fi
    # O Caddy precisa do grupo plataforma para abrir o socket. Grupo novo só vale depois de
    # reiniciar o processo (o reload não basta): restart uma vez, reload nas próximas.
    if id -nG caddy | tr ' ' '\n' | grep -qx "$USUARIO"; then
        systemctl reload caddy
    else
        usermod -aG "$USUARIO" caddy
        systemctl restart caddy
    fi
else
    sed "s/DOMINIO/$DOMINIO/g" "$APP_DIR/deploy/nginx.conf" > /etc/nginx/sites-available/plataforma
    # Sem IPv6 na máquina (alguns VPS), "listen [::]:80" impede o nginx de subir.
    [[ -s /proc/net/if_inet6 ]] || sed -i '/listen \[::\]:80;/d' /etc/nginx/sites-available/plataforma
    ln -sf /etc/nginx/sites-available/plataforma /etc/nginx/sites-enabled/plataforma
    rm -f /etc/nginx/sites-enabled/default
    nginx -t
    systemctl reload nginx
fi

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
  1. HTTPS:   $(if [[ "$SERVIDOR_WEB" == caddy ]]; then echo "automático pelo Caddy (o DNS de $DOMINIO precisa apontar para cá)"; else echo "certbot --nginx -d $DOMINIO --redirect -m SEU-EMAIL --agree-tos -n"; fi)
  2. Admin:   $APP_DIR/deploy/flask.sh criar-admin
  3. Backup:  ajuste $CONF_DIR/backup.env (OCI_BUCKET, OCI_ARGS) e teste com
              $APP_DIR/deploy/backup.sh
  4. Monitor: aponte um monitor externo (ex.: UptimeRobot) para https://$DOMINIO/saude
FIM
