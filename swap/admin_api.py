"""API админ-панели (/api/admin/*). Доступно только роли «администратор» и суперпользователю.

Модерация контента (жалобы, скрытие предложений) остаётся в /api/moderation/* и
доступна также модераторам; здесь — управление пользователями, справочниками и статистика.
"""
from datetime import timedelta

from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from rest_framework import generics, serializers
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import Conflict
from .models import (Category, Message, Offer, OfferStatus, Report, ReportStatus, Request,
                     RequestStatus, Review, User)
from .permissions import IsAdminRole
from .serializers import display_name


# ---------------- статистика ----------------

class StatsView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        now = timezone.now()
        week_ago, two_weeks_ago = now - timedelta(days=7), now - timedelta(days=13)

        def counts(qs, field, choices):
            raw = dict(qs.values_list(field).annotate(c=Count("id")).values_list(field, "c"))
            return {k: raw.get(k, 0) for k in choices}

        users = User.objects.all()
        reg_by_day = dict(
            users.filter(date_joined__date__gte=two_weeks_ago.date())
            .annotate(d=TruncDate("date_joined")).values("d").annotate(c=Count("id")).values_list("d", "c")
        )
        days = [(two_weeks_ago + timedelta(days=i)).date() for i in range(14)]
        review_stats = Review.objects.aggregate(count=Count("id"), avg=Avg("score"))
        top_authors = (
            User.objects.annotate(
                completed=Count("offers__slots__requests",
                                filter=Q(offers__slots__requests__status=RequestStatus.COMPLETED)))
            .filter(completed__gt=0).order_by("-completed", "id")[:5]
        )
        return Response({
            "users": {
                "total": users.count(),
                "active": users.filter(is_active=True).count(),
                "blocked": users.filter(is_active=False).count(),
                "new_7d": users.filter(date_joined__gte=week_ago).count(),
                "google": users.filter(google_sub__isnull=False).count(),
                "by_role": counts(users, "role", User.Role.values),
            },
            "offers": {"total": Offer.objects.count(), "by_status": counts(Offer.objects, "status", OfferStatus.values)},
            "requests": {"total": Request.objects.count(),
                         "by_status": counts(Request.objects, "status", RequestStatus.values)},
            "messages": Message.objects.count(),
            "reviews": {"count": review_stats["count"], "avg": review_stats["avg"]},
            "reports_open": Report.objects.filter(status=ReportStatus.OPEN).count(),
            "categories": list(
                Category.objects.annotate(offers_count=Count("offers", filter=Q(offers__status=OfferStatus.ACTIVE)))
                .values("id", "name", "offers_count").order_by("-offers_count", "name")
            ),
            "registrations": [{"date": d.isoformat(), "count": reg_by_day.get(d, 0)} for d in days],
            "top_authors": [{"id": u.id, "name": display_name(u), "completed": u.completed} for u in top_authors],
        })


# ---------------- пользователи ----------------

class AdminUserSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    google_linked = serializers.SerializerMethodField()
    offers_count = serializers.IntegerField(read_only=True)
    requests_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "name", "role", "is_active", "is_superuser", "date_joined",
                  "last_login", "google_linked", "offers_count", "requests_count"]
        read_only_fields = ["id", "username", "email", "is_superuser", "date_joined", "last_login"]

    def get_name(self, obj):
        return display_name(obj)

    def get_google_linked(self, obj):
        return bool(obj.google_sub)


class AdminUserListView(generics.ListAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AdminUserSerializer

    def get_queryset(self):
        p = self.request.query_params
        qs = User.objects.annotate(
            offers_count=Count("offers", distinct=True),
            requests_count=Count("requests_sent", distinct=True),
        ).order_by("-date_joined", "-id")
        q = p.get("q", "").strip()
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q)
                           | Q(last_name__icontains=q))
        if p.get("role") in User.Role.values:
            qs = qs.filter(role=p["role"])
        if p.get("is_active") in ("true", "false"):
            qs = qs.filter(is_active=p["is_active"] == "true")
        return qs


class AdminUserDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AdminUserSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return User.objects.annotate(
            offers_count=Count("offers", distinct=True),
            requests_count=Count("requests_sent", distinct=True),
        )

    def perform_update(self, serializer):
        target, actor = serializer.instance, self.request.user
        data = serializer.validated_data
        if target.pk == actor.pk:
            raise PermissionDenied("Нельзя менять собственную роль или блокировать себя.")
        if target.is_superuser and not actor.is_superuser:
            raise PermissionDenied("Суперпользователя может изменить только суперпользователь.")
        user = serializer.save()
        if data.get("is_active") is False:
            Token.objects.filter(user=user).delete()  # заблокированный сразу теряет доступ


# ---------------- категории ----------------

class AdminCategorySerializer(serializers.ModelSerializer):
    offers_count = serializers.IntegerField(read_only=True)
    slug = serializers.SlugField(required=False, allow_blank=True)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "offers_count"]

    def validate_name(self, value):
        value = value.strip()
        qs = Category.objects.filter(name__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Категория с таким названием уже есть.")
        return value

    def validate(self, attrs):
        slug = attrs.get("slug")
        if not slug and "name" in attrs and (self.instance is None or "slug" in attrs):
            slug = slugify(attrs["name"]) or "category"
        if slug:
            taken = Category.objects.exclude(pk=getattr(self.instance, "pk", None))
            base, n = slug, 1
            while taken.filter(slug=slug).exists():
                n += 1
                slug = f"{base}-{n}"
            attrs["slug"] = slug
        else:
            attrs.pop("slug", None)
        return attrs


def _categories():
    return Category.objects.annotate(offers_count=Count("offers")).order_by("name")


class AdminCategoryListView(generics.ListCreateAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AdminCategorySerializer
    pagination_class = None

    def get_queryset(self):
        return _categories()

    def create(self, request, *args, **kwargs):
        resp = super().create(request, *args, **kwargs)
        resp.data["offers_count"] = 0
        return resp


class AdminCategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AdminCategorySerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return _categories()

    def perform_destroy(self, instance):
        if instance.offers.exists():
            raise Conflict("В категории есть предложения — сначала перенесите их или оставьте категорию.")
        instance.delete()


# ---------------- предложения (все статусы) ----------------

class AdminOfferSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    category_name = serializers.CharField(source="category.name")
    reports_open = serializers.IntegerField()
    requests_count = serializers.IntegerField()

    class Meta:
        model = Offer
        fields = ["id", "title", "author", "author_name", "category_name", "status", "hidden_reason",
                  "created_at", "reports_open", "requests_count"]

    def get_author_name(self, obj):
        return display_name(obj.author)


class AdminOfferListView(generics.ListAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AdminOfferSerializer

    def get_queryset(self):
        p = self.request.query_params
        qs = Offer.objects.select_related("author", "category").annotate(
            reports_open=Count("reports", filter=Q(reports__status=ReportStatus.OPEN), distinct=True),
            requests_count=Count("slots__requests", distinct=True),
        ).order_by("-created_at", "-id")
        q = p.get("q", "").strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(author__username__icontains=q) | Q(author__first_name__icontains=q))
        if p.get("status") in OfferStatus.values:
            qs = qs.filter(status=p["status"])
        return qs
