"""Шаг сборки на Vercel (запускается после установки зависимостей, см. pyproject.toml).

- Если задан DATABASE_URL (PostgreSQL): применяет миграции, при SEED_DEMO=1 — демо-данные,
  при DJANGO_SUPERUSER_* — создаёт администратора.
- Если базы нет: собирает демо-базу SQLite (demo.sqlite3) внутрь сборки. На каждом
  запущенном экземпляре функции она копируется во временную папку, поэтому изменения
  на сайте не сохраняются надолго. Для настоящей работы подключите PostgreSQL.

collectstatic Vercel запускает сам.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def manage(*args, check=True):
    print("$ python manage.py", " ".join(args), flush=True)
    return subprocess.run([sys.executable, "manage.py", *args], cwd=ROOT, check=check).returncode


def main():
    has_db = bool(os.environ.get("DATABASE_URL", "").strip())
    if not has_db:
        print("DATABASE_URL не задан — собираю демо-базу SQLite (данные временные).", flush=True)
        os.environ["SKILLSWAP_BUILD_DEMO_DB"] = "1"
        demo = ROOT / "demo.sqlite3"
        demo.unlink(missing_ok=True)
    manage("migrate", "--no-input")
    if not has_db or os.environ.get("SEED_DEMO") == "1":
        manage("seed_demo", check=False)  # повторный запуск на непустой базе просто сообщит об этом
    if os.environ.get("DJANGO_SUPERUSER_USERNAME") and os.environ.get("DJANGO_SUPERUSER_PASSWORD"):
        manage("ensure_admin")


if __name__ == "__main__":
    main()
