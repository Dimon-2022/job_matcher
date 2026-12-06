import re

from django.core.mail import mail_admins
from django.urls import reverse

TRUST_AFTER_APPROVED = 2

SUSPICIOUS = re.compile(
    r"telegram|whatsapp|crypto|bitcoin|usdt|western union|gift card|"
    r"registration fee|training fee|upfront|deposit|pay (for|a) (training|course)|"
    r"poplatok|gebühr|оплат\w* за навчання|передоплат\w*|предоплат\w*",
    re.IGNORECASE,
)


def is_trusted_employer(user):
    return getattr(getattr(user, "profile", None), "is_trusted", False)


def looks_suspicious(job):
    text = f"{job.title} {job.company} {job.description} {job.url}"
    return bool(SUSPICIOUS.search(text))


def decide_status(job, user):
    if is_trusted_employer(user) and not looks_suspicious(job):
        return "approved"
    return "pending"


def notify_moderators(job):
    url = reverse("admin:jobs_job_change", args=[job.pk])
    reason = "suspicious wording" if looks_suspicious(job) else "new employer"
    mail_admins(
        subject=f"Job to review: {job.title}",
        message=f"{job.company} — {job.title}\nReason: {reason}\nReview: {url}",
    )


def promote_if_trusted(user):
    profile = getattr(user, "profile", None)
    if profile and not profile.is_trusted:
        if user.jobs.filter(status="approved").count() >= TRUST_AFTER_APPROVED:
            profile.is_trusted = True
            profile.save(update_fields=["is_trusted"])