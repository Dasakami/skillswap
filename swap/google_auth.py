"""Вход через Google (Google Identity Services).

Браузер получает от Google ID-токен (JWT) и отправляет его на POST /api/auth/google.
Сервер проверяет подпись, срок действия и аудиторию (GOOGLE_CLIENT_ID) через
библиотеку google-auth — доверять данным из браузера без проверки нельзя.
"""
import re

from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError

from .models import User

GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def verify_google_token(credential):
    """Возвращает проверенные claims ID-токена или бросает AuthenticationFailed."""
    if not settings.GOOGLE_CLIENT_ID:
        raise ValidationError("Вход через Google не настроен на сервере.")
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    try:
        claims = id_token.verify_oauth2_token(
            credential, google_requests.Request(), settings.GOOGLE_CLIENT_ID, clock_skew_in_seconds=10
        )
    except ValueError:
        raise AuthenticationFailed("Не удалось подтвердить вход через Google. Попробуйте ещё раз.")
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise AuthenticationFailed("Токен выдан не Google.")
    return claims


def _unique_username(email):
    base = re.sub(r"[^\w.@+-]", "", email.split("@")[0])[:120] or "user"
    candidate, n = base, 1
    while User.objects.filter(username__iexact=candidate).exists():
        n += 1
        candidate = f"{base}{n}"
    return candidate


def get_or_create_google_user(claims):
    """Находит пользователя по Google ID, затем по подтверждённому email; иначе создаёт нового.

    Возвращает (user, created).
    """
    sub = claims.get("sub")
    email = (claims.get("email") or "").strip().lower()
    if not sub or not email:
        raise AuthenticationFailed("Google не передал идентификатор или email.")
    if not claims.get("email_verified"):
        raise AuthenticationFailed("Email в аккаунте Google не подтверждён.")

    user = User.objects.filter(google_sub=sub).first()
    created = False
    if user is None:
        user = User.objects.filter(email__iexact=email).first()
        if user is not None:
            # Существующий аккаунт с тем же подтверждённым email — привязываем Google
            if user.google_sub and user.google_sub != sub:
                raise PermissionDenied("Этот email уже привязан к другому аккаунту Google.")
            user.google_sub = sub
            user.save(update_fields=["google_sub"])
        else:
            try:
                with transaction.atomic():
                    user = User(
                        username=_unique_username(email),
                        email=email,
                        first_name=(claims.get("given_name") or claims.get("name") or "")[:150],
                        last_name=(claims.get("family_name") or "")[:150],
                        google_sub=sub,
                    )
                    user.set_unusable_password()  # пароль можно задать позже в профиле
                    user.save()
                    created = True
            except IntegrityError:
                user = User.objects.get(google_sub=sub)  # параллельный первый вход

    if not user.is_active:
        raise PermissionDenied("Аккаунт заблокирован администратором.")
    return user, created
