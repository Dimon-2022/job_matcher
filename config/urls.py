import os

from allauth.account.decorators import secure_admin_login
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

# Admin login goes through allauth (rate limits, verified email).
admin.autodiscover()
admin.site.login = secure_admin_login(admin.site.login)

urlpatterns = [
    # Secret path from .env, e.g. ADMIN_URL=backstage-7f3k2/ — one admin route only.
    path(os.getenv("ADMIN_URL", "admin/"), admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("", include("resumes.urls")),
    path("", include("matching.urls")),
    path("", include("jobs.urls")),
    path("", include("notifications.urls")),
    path("", include("accounts.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)