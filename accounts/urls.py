from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register(
    "contact-messages",
    views.ContactMessageViewSet,
    basename="contact-message",
)

urlpatterns = [
    path("register/", views.RegisterView.as_view(), name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("me/", views.MeView.as_view(), name="me"),
    path(
        "profile/setup/",
        views.ProfileSetupView.as_view(),
        name="profile-setup",
    ),
    path(
        "profile/avatar/",
        views.ProfileAvatarView.as_view(),
        name="profile-avatar",
    ),
    path(
        "change-password/",
        views.ChangePasswordView.as_view(),
        name="change-password",
    ),
    path(
        "forgot-password/",
        views.ForgotPasswordView.as_view(),
        name="forgot-password",
    ),
    path(
        "reset-password/",
        views.ResetPasswordView.as_view(),
        name="reset-password",
    ),
    path("contact/", views.ContactMessageCreateView.as_view(), name="contact"),
    path("users/", views.UserSearchView.as_view(), name="user-search"),
    path("", include(router.urls)),
]
