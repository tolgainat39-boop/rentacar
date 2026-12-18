#!/usr/bin/env bash
set -euo pipefail
cd /opt/eyp
[[ $EUID == 0 && -f manage.py ]] || exit 1
if [[ -e /var/lib/eyp || -e /etc/systemd/system/eyp.service ]] || id eypweb &>/dev/null; then
    echo "Mevcut yapı bulundu. İlk kurulumu tekrarlamayın."
    exit 1
fi
if [[ -n $(ss -Hltn 'sport = :18761') ]]; then echo "18761 kullanımda"; exit 1; fi
plesk bin domain --info uygunotocar.com >/dev/null
dnf install -y python3.12 python3.12-pip
python3.12 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir -r requirements.txt
.venv/bin/python -m pip check
useradd --system --user-group --no-create-home --home-dir /var/lib/eyp --shell /sbin/nologin eypweb
chown -R root:eypweb /opt/eyp
chmod -R g+rX,o-rwx /opt/eyp
install -d -m 700 -o eypweb -g eypweb /var/lib/eyp
runuser -u eypweb -- bash -c 'umask 077; /opt/eyp/.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(64))" > /var/lib/eyp/.secret'
export EYP_LIVE=1 EYP_DATA=/var/lib/eyp
.venv/bin/python manage.py collectstatic --noinput --verbosity 0
manage_eyp() {
    runuser -u eypweb -- env EYP_LIVE=1 EYP_DATA=/var/lib/eyp /opt/eyp/.venv/bin/python manage.py "$@"
}
manage_eyp migrate --noinput
manage_eyp mrt_roles
manage_eyp katalog
manage_eyp check --deploy
install -m 644 deploy/eyp.service /etc/systemd/system/eyp.service
systemctl daemon-reload
systemctl enable --now eyp.service
curl -fsS --retry 8 --retry-connrefused --retry-delay 1 -H 'Host: uygunotocar.com' -H 'X-Forwarded-Proto: https' http://127.0.0.1:18761/login/admin/login | grep 'id_username' >/dev/null
manage_eyp createsuperuser --username eypadmin
