"""A URLconf shaped like a host's: the package's URLs under a prefix of the
host's choosing, and no catch-all, so an address no host serves answers 404."""

from __future__ import annotations

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("framework/", include("panel_framework.urls")),
]
