from django.urls import path

from . import views

urlpatterns = [
    path("profile/", views.ProfileView.as_view(), name="profile"),
    path("profile/export/", views.ExportDataView.as_view(), name="profile_export"),
    path("profile/delete/", views.DeleteAccountView.as_view(), name="profile_delete"),
]