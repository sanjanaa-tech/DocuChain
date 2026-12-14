"""No-trailing-slash routes used by the static frontend.

Mounted before the canonical router in ``config/urls.py``. The literal paths
only match the exact frontend URLs, so all existing ``/api/.../`` endpoints
continue to resolve through ``core.urls``.
"""

from django.urls import path

from . import frontend_views

urlpatterns = [
    path("me", frontend_views.FrontendMeView.as_view(), name="frontend-me"),
    path(
        "auth/logout",
        frontend_views.FrontendLogoutView.as_view(),
        name="frontend-logout",
    ),
    path(
        "documents/stats",
        frontend_views.FrontendDocumentStatsView.as_view(),
        name="frontend-document-stats",
    ),
    path(
        "documents/<int:pk>/verify",
        frontend_views.FrontendDocumentVerifyView.as_view(),
        name="frontend-document-verify",
    ),
    path(
        "documents/<int:pk>",
        frontend_views.FrontendDocumentDetailView.as_view(),
        name="frontend-document-detail",
    ),
    path(
        "documents",
        frontend_views.FrontendDocumentListView.as_view(),
        name="frontend-document-list",
    ),
    path(
        "verifications",
        frontend_views.FrontendVerificationHistoryView.as_view(),
        name="frontend-verification-list",
    ),
    path(
        "notifications/read",
        frontend_views.FrontendNotificationReadView.as_view(),
        name="frontend-notification-read",
    ),
    path(
        "notifications",
        frontend_views.FrontendNotificationListView.as_view(),
        name="frontend-notification-list",
    ),
    path(
        "activity",
        frontend_views.FrontendActivityListView.as_view(),
        name="frontend-activity-list",
    ),
]
