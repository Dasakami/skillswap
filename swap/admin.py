from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.db.models import Count
from django.utils import timezone
from rest_framework.authtoken.models import Token

from . import models

admin.site.site_header = "SkillSwap — администрирование"
admin.site.site_title = "SkillSwap"
admin.site.index_title = "Управление платформой"


# ---------------- пользователи ----------------

class ProfileInline(admin.StackedInline):
    model = models.Profile
    can_delete = False
    extra = 0
    fields = ("bio", "skills", "format", "contact")


@admin.register(models.User)
class UserAdmin(DjangoUserAdmin):
    inlines = [ProfileInline]
    fieldsets = DjangoUserAdmin.fieldsets + (("SkillSwap", {"fields": ("role", "google_sub")}),)
    readonly_fields = ("google_sub", "last_login", "date_joined")
    list_display = ("username", "email", "first_name", "role", "is_active", "via_google", "offers_count",
                    "date_joined")
    list_filter = ("role", "is_active", "is_staff", "date_joined")
    search_fields = ("username", "email", "first_name", "last_name")
    ordering = ("-date_joined",)
    actions = ["block_users", "unblock_users", "make_moderator", "make_participant"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_offers=Count("offers"))

    @admin.display(description="Предложений", ordering="_offers")
    def offers_count(self, obj):
        return obj._offers

    @admin.display(description="Google", boolean=True)
    def via_google(self, obj):
        return bool(obj.google_sub)

    def _others(self, request, queryset):
        return queryset.exclude(pk=request.user.pk)

    @admin.action(description="Заблокировать выбранных")
    def block_users(self, request, queryset):
        qs = self._others(request, queryset)
        Token.objects.filter(user__in=qs).delete()
        n = qs.update(is_active=False)
        self.message_user(request, f"Заблокировано: {n}. Себя заблокировать нельзя.", messages.SUCCESS)

    @admin.action(description="Разблокировать выбранных")
    def unblock_users(self, request, queryset):
        self.message_user(request, f"Разблокировано: {queryset.update(is_active=True)}.", messages.SUCCESS)

    @admin.action(description="Назначить модераторами")
    def make_moderator(self, request, queryset):
        n = self._others(request, queryset).update(role=models.User.Role.MODERATOR)
        self.message_user(request, f"Назначено модераторов: {n}.", messages.SUCCESS)

    @admin.action(description="Сделать обычными участниками")
    def make_participant(self, request, queryset):
        n = self._others(request, queryset).exclude(is_superuser=True).update(role=models.User.Role.PARTICIPANT)
        self.message_user(request, f"Изменено: {n}.", messages.SUCCESS)


# ---------------- справочники ----------------

@admin.register(models.Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "offers_count")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_offers=Count("offers"))

    @admin.display(description="Предложений", ordering="_offers")
    def offers_count(self, obj):
        return obj._offers


# ---------------- предложения ----------------

class SlotInline(admin.TabularInline):
    model = models.Slot
    extra = 0
    fields = ("start_at", "end_at")
    ordering = ("start_at",)


@admin.register(models.Offer)
class OfferAdmin(admin.ModelAdmin):
    inlines = [SlotInline]
    list_display = ("title", "author", "category", "level", "format", "status", "created_at")
    list_filter = ("status", "category", "level", "format", "created_at")
    search_fields = ("title", "description", "author__username", "author__first_name")
    list_select_related = ("author", "category")
    autocomplete_fields = ("author",)
    date_hierarchy = "created_at"
    actions = ["archive", "unhide"]

    @admin.action(description="Отправить в архив")
    def archive(self, request, queryset):
        n = queryset.filter(status=models.OfferStatus.ACTIVE).update(status=models.OfferStatus.ARCHIVED)
        self.message_user(request, f"В архив: {n}.", messages.SUCCESS)

    @admin.action(description="Вернуть скрытые в каталог")
    def unhide(self, request, queryset):
        n = queryset.filter(status=models.OfferStatus.HIDDEN).update(status=models.OfferStatus.ACTIVE, hidden_reason="")
        self.message_user(request, f"Возвращено: {n}.", messages.SUCCESS)


@admin.register(models.Slot)
class SlotAdmin(admin.ModelAdmin):
    list_display = ("offer", "start_at", "end_at")
    list_filter = ("start_at",)
    search_fields = ("offer__title",)
    list_select_related = ("offer",)
    date_hierarchy = "start_at"


# ---------------- заявки, сообщения, отзывы ----------------

class MessageInline(admin.TabularInline):
    model = models.Message
    extra = 0
    fields = ("sender", "text", "created_at")
    readonly_fields = ("sender", "text", "created_at")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(models.Request)
class RequestAdmin(admin.ModelAdmin):
    inlines = [MessageInline]
    list_display = ("id", "offer_title", "student", "slot_start", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("slot__offer__title", "student__username", "student__first_name")
    list_select_related = ("slot__offer", "student")
    raw_id_fields = ("slot", "student")
    # статусы меняются через бизнес-логику (services.py), здесь — только просмотр
    readonly_fields = ("slot", "student", "status", "message", "created_at", "updated_at")

    @admin.display(description="Предложение", ordering="slot__offer__title")
    def offer_title(self, obj):
        return obj.slot.offer.title

    @admin.display(description="Начало", ordering="slot__start_at")
    def slot_start(self, obj):
        return obj.slot.start_at


@admin.register(models.Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("request", "sender", "short_text", "created_at")
    search_fields = ("text", "sender__username")
    list_select_related = ("sender",)
    raw_id_fields = ("request", "sender")

    @admin.display(description="Текст")
    def short_text(self, obj):
        return obj.text[:80]


@admin.register(models.Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("request", "author", "score", "created_at")
    list_filter = ("score", "created_at")
    search_fields = ("text", "author__username")
    raw_id_fields = ("request", "author")


@admin.register(models.Favorite)
class FavoriteAdmin(admin.ModelAdmin):
    list_display = ("user", "offer", "created_at")
    raw_id_fields = ("user", "offer")


# ---------------- жалобы ----------------

@admin.register(models.Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("offer", "reporter", "status", "created_at", "handled_by")
    list_filter = ("status", "created_at")
    search_fields = ("reason", "offer__title", "reporter__username")
    list_select_related = ("offer", "reporter", "handled_by")
    raw_id_fields = ("offer", "reporter", "handled_by")
    actions = ["dismiss"]

    @admin.action(description="Отклонить выбранные жалобы")
    def dismiss(self, request, queryset):
        n = queryset.filter(status=models.ReportStatus.OPEN).update(
            status=models.ReportStatus.DISMISSED, handled_by=request.user, handled_at=timezone.now(),
            resolution="Отклонено администратором")
        self.message_user(request, f"Отклонено: {n}.", messages.SUCCESS)
