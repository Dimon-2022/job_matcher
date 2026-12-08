from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
import os
from django.urls import path, include
from django.contrib import admin
from allauth.account.decorators import secure_admin_login

admin.autodiscover()
admin.site.login = secure_admin_login(admin.site.login)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('resumes.urls')),
    path('', include("matching.urls")),
    path('', include("jobs.urls")),
    path("accounts/", include("allauth.urls")),
    path('', include("notifications.urls")),
    path("", include("accounts.urls")),
    path(os.getenv("ADMIN_URL", "admin/"), admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)