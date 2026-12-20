"""Top-level URL routing.

Every API route lives under ``/api/v1/`` so a future v2 can sit next to it.
Each app contributes its own ``urls.py``; this file only stitches them together.
"""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

# Routes contributed by each app. accounts/inventory/audit register at the root of
# /api/v1/ (e.g. /api/v1/products/); reports are grouped under /api/v1/reports/.
api_v1 = [
    path("", include("accounts.urls")),
    path("", include("inventory.urls")),
    path("", include("audit.urls")),
    path("reports/", include("reports.urls")),
]

urlpatterns = [
    # Django's built-in admin (handy for inspecting data while developing).
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1)),
    # OpenAPI schema (JSON/YAML) and the Swagger UI that renders it. Both are public
    # (permission_classes=[]) so anyone can read the docs; the API itself still needs a token.
    path("api/schema/", SpectacularAPIView.as_view(permission_classes=[]), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema", permission_classes=[]),
        name="docs",
    ),
]
