from django.contrib import admin

from notifications.services import notify_new_match

from .models import CompanyFeed, ExchangeRate, Job, Skill
from .moderation import promote_if_trusted

@admin.action(description="✅ Approve selected jobs")
def approve_jobs(modeladmin, request, queryset):
    approved = 0
    for job in queryset.exclude(status="approved").select_related("owner"):
        Job.objects.filter(pk=job.pk).update(status="approved", moderation_note="")
        job.status = "approved"
        notify_new_match(job)
        if job.owner:
            promote_if_trusted(job.owner)
        approved += 1
    modeladmin.message_user(request, f"Approved {approved} job(s).")


@admin.action(description="⛔ Reject selected jobs")
def reject_jobs(modeladmin, request, queryset):
    count = queryset.update(status="rejected")
    modeladmin.message_user(request, f"Rejected {count} job(s). Add a note so the employer knows why.")


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("title", "company", "owner", "source", "status", "is_open", "created_at")
    list_filter = ("status", "source", "is_open")
    search_fields = ("title", "company", "description")
    actions = [approve_jobs, reject_jobs]
    exclude = ("embedding",)
    readonly_fields = ("skills",)


@admin.register(Skill)
class SkillAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(CompanyFeed)
class CompanyFeedAdmin(admin.ModelAdmin):
    list_display = ("name", "ats", "slug", "is_active")
    list_filter = ("ats", "is_active")
    list_editable = ("is_active",)


@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
    list_display = ("currency", "per_eur", "updated_at")
    readonly_fields = ("currency", "per_eur", "updated_at")