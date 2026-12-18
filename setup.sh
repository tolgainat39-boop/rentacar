set -eu
python3 -m venv .venv
.venv/bin/pip install --no-cache-dir -r requirements.txt
if [ ! -f .secret ]; then
    (umask 077 && .venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(64))' > .secret)
fi
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py mrt_roles
