"""Настройки SkillSwap.

Вся конфигурация, зависящая от окружения, читается из переменных окружения
(см. .env.example). Без переменных проект запускается локально на SQLite
в режиме разработки; для продакшна достаточно задать DJANGO_DEBUG=0,
DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS и DATABASE_URL.
"""
import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# Локальный .env (если есть) — удобно при разработке; на сервере переменные задаёт окружение.
try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:  # python-dotenv не обязателен
    pass


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return env(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [x.strip() for x in env(name, default).split(",") if x.strip()]


ON_VERCEL = bool(env("VERCEL"))
# на Vercel по умолчанию продакшн-режим, локально — режим разработки
DEBUG = env_bool("DJANGO_DEBUG", not ON_VERCEL)

_DEV_KEY = "dev-insecure-key-change-me"
SECRET_KEY = env("DJANGO_SECRET_KEY", _DEV_KEY)
if not DEBUG and SECRET_KEY == _DEV_KEY:
    raise ImproperlyConfigured("В продакшне (DJANGO_DEBUG=0) нужно задать DJANGO_SECRET_KEY.")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
# Vercel сам передаёт домены деплоя — добавляем их, чтобы открывались и превью-сборки.
for _var in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
    if env(_var):
        ALLOWED_HOSTS.append(env(_var))
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS") + [
    f"https://{h.lstrip('.')}" for h in ALLOWED_HOSTS if h not in ("localhost", "127.0.0.1", "*")
]

SITE_NAME = "SkillSwap"
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "swap",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "frontend"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

# DATABASE_URL (postgres://user:pass@host:5432/db) имеет приоритет; иначе — локальный SQLite.
_sqlite_path = Path(env("SQLITE_DB_PATH", str(BASE_DIR / "db.sqlite3")))
if ON_VERCEL and not env("DATABASE_URL", "").strip():
    # Демо-режим на Vercel без PostgreSQL: база собирается при билде (scripts/vercel_build.py),
    # а в рантайме копируется в /tmp — файловая система функции только для чтения.
    _bundled = BASE_DIR / "demo.sqlite3"
    if env("SKILLSWAP_BUILD_DEMO_DB"):
        _sqlite_path = _bundled
    else:
        import shutil
        _sqlite_path = Path("/tmp/skillswap-demo.sqlite3")
        if not _sqlite_path.exists() and _bundled.exists():
            shutil.copyfile(_bundled, _sqlite_path)
# пустая переменная (DATABASE_URL=) считается незаданной
DATABASES = {
    "default": dj_database_url.parse(
        env("DATABASE_URL", "").strip() or f"sqlite:///{_sqlite_path}",
        conn_max_age=int(env("DB_CONN_MAX_AGE", "60")),
        conn_health_checks=True,
        ssl_require=env_bool("DB_SSL_REQUIRE", False),
    )
}

AUTH_USER_MODEL = "swap.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru"
TIME_ZONE = "UTC"  # в БД и API всё хранится в UTC, браузер сам показывает местное время
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "frontend" / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.TokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "URL_FORMAT_OVERRIDE": None,
    "DEFAULT_PAGINATION_CLASS": "swap.pagination.DefaultPagination",
    "EXCEPTION_HANDLER": "swap.exceptions.handler",
    # Ограничение частоты только для входа/регистрации — защита от перебора паролей.
    "DEFAULT_THROTTLE_RATES": {
        "auth": env("THROTTLE_AUTH", "20/min"),
    },
}

# ---------- безопасность (включается автоматически при DEBUG=0) ----------
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "2592000"))  # 30 дней
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
    # Google Identity Services открывает всплывающее окно — нужен same-origin-allow-popups.
    SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin-allow-popups"
    X_FRAME_OPTIONS = "DENY"
# Preload в списки браузеров — отдельное решение владельца домена, не включаем по умолчанию.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
# healthcheck должен отвечать по HTTP внутри Docker-сети
SECURE_REDIRECT_EXEMPT = [r"^api/health$"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {"django.db.backends": {"level": "WARNING"}},
}
if "test" in sys.argv[1:2]:
    # В тестах 4xx — ожидаемое поведение, не засоряем вывод
    LOGGING["loggers"]["django.request"] = {"level": "ERROR"}
    WHITENOISE_AUTOREFRESH = True
