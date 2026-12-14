from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("folders", views.FolderViewSet, basename="folder")
router.register("documents", views.DocumentViewSet, basename="document")
router.register("activity", views.ActivityLogViewSet, basename="activity")
router.register(
    "verifications",
    views.VerificationHistoryViewSet,
    basename="verification",
)
router.register(
    "notifications",
    views.NotificationViewSet,
    basename="notification",
)

urlpatterns = [
    path("health/", views.HealthCheckView.as_view(), name="health-check"),
    path("", include(router.urls)),
]
