from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    # No-trailing-slash contract used by the static frontend (js/api.js).
    path("api/", include("core.frontend_urls")),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("core.urls")),
]
