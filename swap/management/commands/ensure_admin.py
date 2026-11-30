"""Создаёт (или обновляет) администратора из переменных окружения.

DJANGO_SUPERUSER_USERNAME, DJANGO_SUPERUSER_PASSWORD, DJANGO_SUPERUSER_EMAIL.
Идемпотентна: безопасно вызывать при каждом старте контейнера.
"""
import os

from django.core.management.base import BaseCommand, CommandError

from swap.models import User


class Command(BaseCommand):
    help = "Создаёт администратора из переменных окружения DJANGO_SUPERUSER_*."

    def handle(self, *args, **opts):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL") or f"{username}@skillswap.local"
        if not username or not password:
            raise CommandError("Задайте DJANGO_SUPERUSER_USERNAME и DJANGO_SUPERUSER_PASSWORD.")
        user, created = User.objects.get_or_create(username=username, defaults={"email": email})
        user.is_staff = user.is_superuser = True
        user.role = User.Role.ADMIN
        if created:
            user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(
            f"Администратор {username} {'создан' if created else 'уже существует, права подтверждены'}."))
