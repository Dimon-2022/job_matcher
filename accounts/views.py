from datetime import timedelta

from django.db.models import Count, Q
from matching.services import find_matching_jobs

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import UpdateView

from django.contrib import messages
from django.contrib.auth import logout
from django.http import JsonResponse
from django.views import View
from django.views.generic import FormView

from .forms import DeleteAccountForm, ProfileForm

from jobs.models import Application, Job

from .forms import ProfileForm
from .models import Profile

ACTIVITY_WEEKS = 52


def build_activity(queryset, weeks=ACTIVITY_WEEKS):
    today = timezone.localdate()
    start = today - timedelta(days=today.weekday(), weeks=weeks - 1)

    counts = dict(
        queryset.filter(created_at__date__gte=start)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(n=Count("id"))
        .values_list("day", "n")
    )

    grid = []
    for w in range(weeks):
        week = []
        for d in range(7):
            day = start + timedelta(weeks=w, days=d)
            n = counts.get(day, 0)
            week.append({
                "date": day,
                "count": n,
                "level": min(n, 4),      # 0..4 → відтінок зеленого
                "future": day > today,
            })
        grid.append(week)

    return grid, sum(counts.values())


class ProfileView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    form_class = ProfileForm
    template_name = "accounts/profile.html"
    success_url = reverse_lazy("profile")
    success_message = "Profile saved."

    def get_object(self, queryset=None):
        return get_object_or_404(Profile, user=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        if self.object.role == "employer":
            activity_qs = Job.objects.filter(owner=user)
            context["activity_label"] = "jobs posted"
        else:
            applications = Application.objects.filter(user=user)
            activity_qs = applications
            context["activity_label"] = "applications"
            month_start = timezone.localdate().replace(day=1)
            context["application_stats"] = applications.aggregate(
                total=Count("id"),
                this_month=Count("id", filter=Q(created_at__date__gte=month_start)),
                interviews=Count("id", filter=Q(status="interview")),
                offers=Count("id", filter=Q(status="offer")),
            )
            context["recent_applications"] = applications.select_related("job")[:10]

            latest = user.resumes.order_by("-uploaded_at").first()
            context["latest_resume"] = latest
            context["resume_skills"] = latest.skills.all() if latest else None

            if latest and latest.embedding is not None:
                applied_ids = set(applications.values_list("job_id", flat=True))
                context["recommended_jobs"] = [
                    job for job in find_matching_jobs(latest) if job.pk not in applied_ids
                ][:5]

        context["activity"], context["activity_total"] = build_activity(activity_qs)
        return context

class ExportDataView(LoginRequiredMixin, View):

    def get(self, request):
        user = request.user
        profile = getattr(user, "profile", None)

        data = {
            "exported_at": timezone.now().isoformat(),
            "account": {
                "email": user.email,
                "joined": user.date_joined.isoformat(),
                "last_login": user.last_login.isoformat() if user.last_login else None,
            },
            "profile": {
                "role": profile.role,
                "bio": profile.bio,
                "city": profile.city,
                "open_to_remote": profile.open_to_remote,
            } if profile else None,
            "resumes": [
                {
                    "uploaded_at": resume.uploaded_at.isoformat(),
                    "skills": [skill.name for skill in resume.skills.all()],
                    "text": resume.text,
                }
                for resume in user.resumes.prefetch_related("skills")
            ],
            "applications": [
                {
                    "job": app.job.title,
                    "company": app.job.company,
                    "status": app.status,
                    "applied_at": app.created_at.isoformat(),
                }
                for app in user.applications.select_related("job")
            ],
            "jobs_posted": [
                {"title": job.title, "company": job.company, "status": job.status, "created_at": job.created_at.isoformat()}
                for job in user.jobs.all()
            ],
            "notifications": [
                {"message": n.message, "created_at": n.created_at.isoformat(), "read": n.is_read}
                for n in user.notifications.all()
            ],
        }

        response = JsonResponse(data, json_dumps_params={"indent": 2, "ensure_ascii": False})
        response["Content-Disposition"] = 'attachment; filename="my-data.json"'
        return response


class DeleteAccountView(LoginRequiredMixin, FormView):
    template_name = "accounts/delete_account.html"
    form_class = DeleteAccountForm
    success_url = reverse_lazy("job_list")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        user = self.request.user

        for resume in user.resumes.all():
            resume.file.delete(save=False)

        user.jobs.all().delete()

        logout(self.request)
        user.delete()

        messages.success(self.request, "Your account and all your data have been deleted.")
        return super().form_valid(form)