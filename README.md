# SkillSwap — обмен навыками между студентами

[![CI](https://github.com/Dasakami/skillswap/actions/workflows/ci.yml/badge.svg)](https://github.com/Dasakami/skillswap/actions/workflows/ci.yml)

Студенты публикуют занятия по тому, что умеют, со свободными слотами по времени, а другие записываются на эти слоты. После подтверждения открываются чат и контакты, после занятия ученик оставляет отзыв. Модераторы разбирают жалобы, администраторы управляют пользователями и справочниками.

**Стек:** Django 5 + Django REST Framework, PostgreSQL (или SQLite локально), фронтенд на HTML, CSS и vanilla JS, который раздаёт тот же Django. Запуск через Docker, деплой на Vercel, CI в GitHub Actions.

## Возможности

| Для кого | Что есть |
|---|---|
| Гость | Главная с ближайшими слотами, каталог с поиском и фильтрами, карточки, профили, инструкции, FAQ, правила |
| Участник | Регистрация по логину или через **Google**, профиль, смена пароля, свои предложения и слоты, заявки, чат встречи, отзывы, избранное, жалобы |
| Модератор | Очередь жалоб, скрытие и возврат предложений с указанием причины |
| Администратор | **Админ-панель** `#/admin`: статистика, пользователи (роли, блокировка), категории, все предложения. Плюс расширенная Django-админка `/admin/` |

## Быстрый старт

### Локально (Windows / macOS / Linux)

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Откройте <http://127.0.0.1:8000>. Без настроек используется SQLite (`db.sqlite3`) в режиме разработки. Чтобы поменять параметры, скопируйте `.env.example` в `.env`.

Тесты: `python manage.py test` (используют отдельную временную базу).

### Docker

```bash
docker compose up --build
```

Поднимаются PostgreSQL 16 и приложение на gunicorn: <http://localhost:8000>. При первом старте применяются миграции и загружаются демо-данные (`SEED_DEMO=1`). Чтобы создать своего администратора, задайте `DJANGO_SUPERUSER_USERNAME` и `DJANGO_SUPERUSER_PASSWORD` в `.env` или в окружении.

### Vercel

Проект запускается на нативном Django-рантайме Vercel (`config/wsgi.py`), статику Vercel собирает и раздаёт через CDN сам.

1. Импортируйте репозиторий в Vercel (Framework: Django определится автоматически).
2. Задайте переменные окружения: обязательно `DJANGO_SECRET_KEY`; для постоянных данных `DATABASE_URL` (Neon, Supabase или Vercel Postgres из Marketplace); по желанию `GOOGLE_CLIENT_ID`, `DJANGO_SUPERUSER_USERNAME` и `DJANGO_SUPERUSER_PASSWORD`, `SEED_DEMO=1`.
3. При сборке `scripts/vercel_build.py` применяет миграции к PostgreSQL.

**Без `DATABASE_URL`** сайт работает в демо-режиме: база SQLite с демо-данными собирается при билде и копируется во временную папку функции. Сайт полностью работает, но изменения сбрасываются при перезапуске экземпляра. Для защиты проекта этого достаточно, для реального использования подключите PostgreSQL.

## Переменные окружения

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `DJANGO_DEBUG` | `1` локально, `0` на Vercel | Режим разработки |
| `DJANGO_SECRET_KEY` | ключ для разработки | **Обязателен** при `DEBUG=0` |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Домены сайта через запятую (домены Vercel добавляются сами) |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | — | Дополнительные источники для CSRF (`https://...`) |
| `DATABASE_URL` | — (SQLite) | `postgres://user:pass@host:5432/db` |
| `DB_SSL_REQUIRE` | `0` | `1` для облачных PostgreSQL, где обязателен SSL |
| `SQLITE_DB_PATH` | `db.sqlite3` | Путь к SQLite, если `DATABASE_URL` не задан |
| `GOOGLE_CLIENT_ID` | — | OAuth Client ID для входа через Google; без него кнопка скрыта |
| `DJANGO_SECURE_SSL_REDIRECT` | `1` при `DEBUG=0` | Перенаправление на HTTPS (в локальном Docker `0`) |
| `THROTTLE_AUTH` | `20/min` | Лимит попыток входа, регистрации и смены пароля |
| `SEED_DEMO` | `0` (`1` в compose) | Загрузить демо-данные при старте или сборке |
| `DJANGO_SUPERUSER_USERNAME` / `_PASSWORD` / `_EMAIL` | — | Создать администратора при старте или сборке |

### Как включить вход через Google

1. В [Google Cloud Console](https://console.cloud.google.com/apis/credentials) создайте **OAuth client ID** типа *Web application*.
2. В *Authorized JavaScript origins* добавьте адрес сайта, например `http://localhost:8000` и `https://<проект>.vercel.app`.
3. Передайте Client ID в переменную `GOOGLE_CLIENT_ID`. Секрет клиента не нужен: сервер проверяет подпись ID-токена через библиотеку `google-auth`.

Если email в Google совпадает с уже зарегистрированным и подтверждён, аккаунты объединяются. Новый пользователь создаётся без пароля и может задать его в профиле.

## Демо-аккаунты (пароль у всех `demo12345`)

| Роль | Логин |
|---|---|
| Участники | `anna`, `boris`, `vera`, `gleb`, `dina`, `egor` |
| Модератор | `moderator` |
| Администратор | `admin` (админ-панель `#/admin` и Django-админка `/admin/`) |

## Инструкция администратора

- **Админ-панель** (`#/admin`, пункт меню «Админ-панель»):
  - *Обзор*: число пользователей, предложений, встреч, средняя оценка, открытые жалобы, регистрации за 14 дней, лучшие авторы.
  - *Пользователи*: поиск по логину, имени и email, фильтр по роли и статусу. Роль меняется выпадающим списком, «Заблокировать» сразу закрывает пользователю доступ (токены отзываются). Себя изменить нельзя, суперпользователя может изменить только суперпользователь.
  - *Категории*: добавление (slug генерируется сам), переименование, удаление пустых категорий.
  - *Предложения*: все предложения с любым статусом, числом заявок и открытых жалоб; скрытие с причиной и возврат.
- **Django-админка** (`/admin/`, только для `is_staff`): полный доступ к данным, массовые действия (блокировка, назначение модераторов, архив, возврат скрытых, отклонение жалоб). Статусы заявок там только для чтения, они меняются через бизнес-логику.
- Модерация жалоб: раздел «Модерация» (доступен и модераторам).

## API (префикс `/api`, JSON, заголовок `Authorization: Token <token>`)

| Метод и путь | Доступ | Описание |
|---|---|---|
| GET `/health` · GET `/config` | все | проверка живости · публичные настройки фронтенда |
| POST `/auth/register`, `/auth/login`, `/auth/logout` | все / авторизованный | токен; роль при регистрации всегда «участник» |
| POST `/auth/google` | все | `{credential}`: ID-токен Google, возвращает токен |
| GET, PATCH `/me` · POST `/me/password` | авторизованный | свой профиль · смена пароля (выдаёт новый токен) |
| GET `/users/{id}` | все | профиль, предложения, отзывы; `contact` только владельцу и подтверждённому партнёру |
| GET `/categories` | все | справочник |
| GET `/offers?q=&category=&level=&format=&author=&ordering=&page=` | все | каталог (только активные) |
| POST `/offers` | участник | создание, можно сразу со `slots: [{start_at, end_at}]` |
| GET `/offers/{id}` · PATCH `/offers/{id}` | все · автор | карточка · редактирование |
| POST `/offers/{id}/archive` · `/offers/{id}/slots` | автор | архив · добавить слот |
| GET `/offers/mine` · `/offers/favorites` | авторизованный | мои · избранное |
| POST/DELETE `/offers/{id}/favorite` · POST `/offers/{id}/report` | авторизованный | избранное · жалоба |
| POST `/slots/{id}/requests` | авторизованный | заявка на слот |
| GET `/requests?box=incoming\|outgoing&status=` · GET `/requests/{id}` | участники заявки | список / детали |
| POST `/requests/{id}/accept\|reject\|cancel\|complete` | см. ниже | смена статуса |
| GET/POST `/requests/{id}/messages` · POST `/requests/{id}/review` | участники встречи · ученик | чат · отзыв `{score: 1..5, text}` |
| GET `/moderation/reports` · POST `/moderation/reports/{id}/resolve` | модератор | `{action: hide\|dismiss, reason}` |
| POST `/moderation/offers/{id}/hide\|unhide` | модератор | скрыть / вернуть |
| GET `/admin/stats` | администратор | статистика платформы |
| GET `/admin/users?q=&role=&is_active=` · PATCH `/admin/users/{id}` | администратор | пользователи; меняются `role`, `is_active` |
| GET, POST `/admin/categories` · PATCH, DELETE `/admin/categories/{id}` | администратор | категории (удаляются только пустые, иначе 409) |
| GET `/admin/offers?q=&status=` | администратор | все предложения |

**Коды ошибок:** 400 — ошибки ввода (`{"detail": "...", "errors": {"поле": ["..."]}}`), 401 — нет входа, 403 — нет прав, 404 — не найдено (скрытые предложения для посторонних тоже 404), 409 — конфликт состояния, 429 — слишком много попыток входа.

## Статусы заявки

```
pending ──accept (автор)──► accepted ──complete (автор, после начала слота)──► completed
   │ ├─reject (автор)──► rejected              │
   │ └─cancel (ученик)─► cancelled ◄─cancel (любой участник, до начала)
```
Принятие атомарно: слот блокируется, остальные `pending` на этот слот автоматически становятся `rejected`. Вторая принятая заявка на слот невозможна и на уровне БД (частичный уникальный индекс). Подробности — в `docs/ER.md`.

## Сценарий проверки на защите

1. Войти как `anna` → «Мои предложения» → создать предложение со слотом.
2. В другом браузере (или в режиме инкогнито) войти как `egor` → записаться на слот.
3. `anna` → «Мои встречи» → «Принять» → обмен сообщениями в «Чате».
4. Завершить встречу можно только после начала слота: для демонстрации создайте слот на ближайшие 1–2 минуты. Готовые примеры: `anna` была на занятии у `boris` (встреча завершена, отзыв есть); `boris` был у `vera` (завершена, отзыва нет), так что под `boris` можно показать форму отзыва.
5. Права: посторонний (`dina`) на `GET /api/requests/{id}/messages` получает 403; контакт `anna` виден только `boris` и ей самой.
6. Модерация: войти как `moderator` → «Модерация» → скрыть предложение с причиной → оно пропало из каталога.
7. Администрирование: войти как `admin` → «Админ-панель» → статистика, сменить роль или заблокировать пользователя, добавить категорию.

## Структура

```
config/settings.py      настройки (всё зависящее от окружения — через переменные)
swap/models.py          модели и ограничения БД
swap/services.py        бизнес-правила и переходы статусов (транзакции, блокировки)
swap/views.py           API участников и модерации
swap/admin_api.py       API админ-панели
swap/google_auth.py     проверка ID-токена Google и привязка аккаунтов
swap/admin.py           Django-админка
swap/tests.py           автотесты (56)
swap/management/commands/  seed_demo, ensure_admin
frontend/               index.html + static/app.js (ядро), pages.js (главная и инструкции), admin.js, style.css
Dockerfile, docker-compose.yml, docker/entrypoint.sh
vercel.json, pyproject.toml, scripts/vercel_build.py
.github/workflows/ci.yml   тесты на SQLite и PostgreSQL, check --deploy, сборка Docker
docs/ER.md              ER-диаграмма и обоснование модели
```

## Что осталось за рамками

Видеозвонки, платные занятия, рейтинговая модель, уведомления по email, восстановление пароля по почте.
