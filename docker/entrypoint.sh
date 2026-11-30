#!/bin/sh
set -e
export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings}"

# Ждём БД (docker-compose тоже ждёт healthcheck, это страховка для других окружений)
python - <<'PY'
import sys, time
import django
django.setup()
from django.db import connection
for i in range(30):
    try:
        connection.ensure_connection()
        break
    except Exception as exc:
        print(f"Ожидание базы данных... ({exc.__class__.__name__})", flush=True)
        time.sleep(2)
else:
    sys.exit("База данных недоступна")
PY

python manage.py migrate --no-input

if [ "${SEED_DEMO:-0}" = "1" ]; then
    python manage.py seed_demo || echo "Демо-данные уже есть — пропускаю."
fi

if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
    python manage.py ensure_admin
fi

exec "$@"
