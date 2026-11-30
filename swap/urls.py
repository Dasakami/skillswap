from django.urls import path
from rest_framework.routers import SimpleRouter

from . import admin_api, views

router = SimpleRouter(trailing_slash=False)
router.register("offers", views.OfferViewSet, basename="offer")

urlpatterns = [
    path("health", views.HealthView.as_view()),
    path("auth/register", views.RegisterView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/google", views.GoogleLoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("config", views.PublicConfigView.as_view()),
    path("me", views.MeView.as_view()),
    path("me/password", views.PasswordChangeView.as_view()),
    path("users/<int:pk>", views.UserDetailView.as_view()),
    path("categories", views.CategoryListView.as_view()),

    path("slots/<int:pk>/requests", views.SlotRequestView.as_view()),
    path("requests", views.RequestListView.as_view()),
    path("requests/<int:pk>", views.RequestDetailView.as_view()),
    path("requests/<int:pk>/accept", views.AcceptView),
    path("requests/<int:pk>/reject", views.RejectView),
    path("requests/<int:pk>/cancel", views.CancelView),
    path("requests/<int:pk>/complete", views.CompleteView),
    path("requests/<int:pk>/messages", views.MessageListCreateView.as_view()),
    path("requests/<int:pk>/review", views.ReviewCreateView.as_view()),

    path("moderation/reports", views.ReportListView.as_view()),
    path("moderation/reports/<int:pk>/resolve", views.ReportResolveView.as_view()),
    path("moderation/offers/<int:pk>/hide", views.OfferHideView.as_view()),
    path("moderation/offers/<int:pk>/unhide", views.OfferUnhideView.as_view()),

    path("admin/stats", admin_api.StatsView.as_view()),
    path("admin/users", admin_api.AdminUserListView.as_view()),
    path("admin/users/<int:pk>", admin_api.AdminUserDetailView.as_view()),
    path("admin/categories", admin_api.AdminCategoryListView.as_view()),
    path("admin/categories/<int:pk>", admin_api.AdminCategoryDetailView.as_view()),
    path("admin/offers", admin_api.AdminOfferListView.as_view()),
] + router.urls
