from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from jobs.models import Job, Skill
from matching.services import get_embedding
from resumes.models import Resume

from .models import Notification

JOB_DATA = {
    "title": "Junior Python Developer",
    "company": "Acme",
    "location": "",
    "work_mode": "remote",
    "category": "backend",
    "level": "junior",
    "job_type": "full_time",
    "description": "We are looking for a junior Python developer to build web apps with Django.",
}


class NotificationTriggerTests(TestCase):

    def setUp(self):
        self.python = Skill.objects.get_or_create(name="Python")[0]
        self.django = Skill.objects.get_or_create(name="Django")[0]

        self.employer = User.objects.create_user(username="employer", password="pass12345")
        Profile.objects.create(user=self.employer, role="employer")

        self.seeker = User.objects.create_user(username="seeker", password="pass12345")
        Profile.objects.create(user=self.seeker, role="seeker")

        text = "Junior Python developer. Built web applications with Django and PostgreSQL."
        resume = Resume.objects.create(
            owner=self.seeker,
            file="resumes/test.pdf",
            text=text,
            embedding=get_embedding(text),
        )
        resume.skills.set([self.python, self.django])

    def make_trusted(self):
        self.employer.profile.is_trusted = True
        self.employer.profile.save()

    def post_job(self):
        self.client.force_login(self.employer)
        self.client.post(reverse("job_create"), JOB_DATA)
        return Job.objects.get(company="Acme")

    # ---------- нова вакансія ----------

    def test_matching_job_notifies_seeker(self):
        self.make_trusted()

        self.post_job()

        self.assertTrue(Notification.objects.filter(user=self.seeker, kind="new_match").exists())

    def test_pending_job_does_not_notify_until_approved(self):
        job = self.post_job()  # недовірений роботодавець → на перевірці

        self.assertEqual(job.status, "pending")
        self.assertFalse(Notification.objects.filter(user=self.seeker, kind="new_match").exists())

    def test_approving_job_in_admin_notifies_seeker(self):
        job = self.post_job()
        admin_user = User.objects.create_superuser(username="admin", password="pass12345", email="a@example.com")
        self.client.force_login(admin_user)

        self.client.post(reverse("admin:jobs_job_changelist"), {
            "action": "approve_jobs",
            "_selected_action": [job.pk],
        })

        job.refresh_from_db()
        self.assertEqual(job.status, "approved")
        self.assertTrue(Notification.objects.filter(user=self.seeker, kind="new_match", job=job).exists())

    def test_same_job_does_not_notify_twice(self):
        self.make_trusted()
        job = self.post_job()

        from notifications.services import notify_new_match
        notify_new_match(job)  # повторний виклик

        self.assertEqual(Notification.objects.filter(user=self.seeker, kind="new_match", job=job).count(), 1)

    # ---------- закриття ----------

    def test_closing_job_notifies_matched_seeker(self):
        self.make_trusted()
        job = self.post_job()

        self.client.post(reverse("job_toggle_open", args=[job.pk]))

        self.assertTrue(Notification.objects.filter(user=self.seeker, kind="job_closed", job=job).exists())


class NotificationViewsTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username="seeker", password="pass12345")
        Profile.objects.create(user=self.user, role="seeker")
        self.notification = Notification.objects.create(
            user=self.user, kind="new_match", message="New job matches your resume", url="/",
        )
        self.client.force_login(self.user)

    def test_toasts_are_shown_once(self):
        response = self.client.get(reverse("notification_toasts"))
        self.assertContains(response, "New job matches your resume")

        response = self.client.get(reverse("notification_toasts"))
        self.assertNotContains(response, "New job matches your resume")

    def test_list_marks_all_as_read(self):
        response = self.client.get(reverse("notification_list"))

        self.assertContains(response, "New job matches your resume")
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)

    def test_open_marks_read_and_redirects(self):
        response = self.client.get(reverse("notification_open", args=[self.notification.pk]))

        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)

    def test_cannot_open_someone_elses_notification(self):
        other = User.objects.create_user(username="other", password="pass12345")
        self.client.force_login(other)

        response = self.client.get(reverse("notification_open", args=[self.notification.pk]))

        self.assertEqual(response.status_code, 404)


class CleanupNotificationsTests(TestCase):

    def test_deletes_only_old_read_notifications(self):
        user = User.objects.create_user(username="u", password="pass12345")
        old_read = Notification.objects.create(user=user, kind="new_match", message="old", is_read=True)
        old_unread = Notification.objects.create(user=user, kind="new_match", message="old unread")
        fresh_read = Notification.objects.create(user=user, kind="new_match", message="fresh", is_read=True)
        Notification.objects.filter(pk__in=[old_read.pk, old_unread.pk]).update(
            created_at=timezone.now() - timedelta(days=40)
        )

        call_command("cleanup_notifications", "--days", "30", stdout=StringIO())

        remaining = set(Notification.objects.values_list("pk", flat=True))
        self.assertNotIn(old_read.pk, remaining)
        self.assertIn(old_unread.pk, remaining)  # непрочитане не чіпаємо, навіть старе
        self.assertIn(fresh_read.pk, remaining)