#!/usr/bin/env bash
# Yangilash: serverda <APP_DIR> ichida `bash deploy/deploy.sh` (branch — main).
set -euo pipefail
cd "$(dirname "$0")/.."
export DJANGO_SETTINGS_MODULE=config.settings.production

git pull --ff-only origin main
venv/bin/pip install -q -r requirements/production.txt
venv/bin/python manage.py migrate --noinput
venv/bin/python manage.py collectstatic --noinput -v 0
venv/bin/python manage.py check --deploy --fail-level ERROR
sudo supervisorctl restart edu_back
echo "OK: $(git log --oneline -1)"
