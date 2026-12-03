from django.urls import path

from . import views

urlpatterns = [
    path("", views.JobListView.as_view(), name="job_list"),
    path("mine/", views.MyJobsView.as_view(), name="my_jobs"),
    path("new/", views.JobCreateView.as_view(), name="job_create"),
    path("<int:pk>/", views.JobDetailView.as_view(), name="job_detail"),
    path("<int:pk>/edit/", views.JobUpdateView.as_view(), name="job_update"),
    path("<int:pk>/delete/", views.JobDeleteView.as_view(), name="job_delete"),
    path("stats/", views.StatsView.as_view(), name="job_stats"),
    path("students/", views.StudentJobsView.as_view(), name="student_jobs"),
    path("freelance/", views.FreelanceJobsView.as_view(), name="freelance_jobs"),
    path("<int:pk>/toggle/", views.JobToggleOpenView.as_view(), name="job_toggle_open"),
    path("<int:pk>/insight/", views.JobInsightView.as_view(), name="job_insight"),
    path("closed/", views.ClosedJobsView.as_view(), name="closed_jobs"),
    path("<int:pk>/apply/", views.JobApplyView.as_view(), name="job_apply"),
    path("applications/<int:pk>/status/", views.ApplicationStatusView.as_view(), name="application_status"),
]