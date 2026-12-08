from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .moderation import looks_suspicious

from accounts.models import Profile

from .geo import default_currency, detect_country
from .models import Application, CompanyFeed, ExchangeRate, Job
from .templatetags.job_extras import ago

from .language import detect_language


# =====================================================================
# Access, CRUD, list of vacancies
# =====================================================================

class JobAccessTests(TestCase):

    def setUp(self):
        self.employer = User.objects.create_user(username="employer", password="pass12345")
        Profile.objects.create(user=self.employer, role="employer")

        self.other_employer = User.objects.create_user(username="other", password="pass12345")
        Profile.objects.create(user=self.other_employer, role="employer")

        self.seeker = User.objects.create_user(username="seeker", password="pass12345")
        Profile.objects.create(user=self.seeker, role="seeker")

        self.job = Job.objects.create(
            title="Python Developer",
            company="CodeWave",
            location="Košice",
            description="Build web apps with Django.",
            owner=self.employer,
        )

    def test_guest_redirected_to_login(self):
        response = self.client.get(reverse("job_create"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_login"), response.url)

    def test_seeker_cannot_create_job(self):
        self.client.force_login(self.seeker)
        response = self.client.get(reverse("job_create"))
        self.assertEqual(response.status_code, 403)

    def test_owner_can_close_job(self):
        self.client.force_login(self.employer)
        response = self.client.post(reverse("job_toggle_open", args=[self.job.pk]))
        self.assertEqual(response.status_code, 302)
        self.job.refresh_from_db()
        self.assertFalse(self.job.is_open)

    def test_other_employer_cannot_close_job(self):
        self.client.force_login(self.other_employer)
        response = self.client.post(reverse("job_toggle_open", args=[self.job.pk]))
        self.assertEqual(response.status_code, 404)
        self.job.refresh_from_db()
        self.assertTrue(self.job.is_open)

    def test_toggle_requires_post(self):
        self.client.force_login(self.employer)
        response = self.client.get(reverse("job_toggle_open", args=[self.job.pk]))
        self.assertEqual(response.status_code, 405)

    def test_insight_shows_similar_open_jobs(self):
        self.job.is_open = False
        self.job.save()
        similar = Job.objects.create(
            title="Django Developer", company="WebCo",
            description="Build web apps with Django and Python.",
        )

        response = self.client.get(reverse("job_insight", args=[self.job.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertIn(similar, response.context["similar_jobs"])
        self.assertIsNone(response.context["match"])

    def test_closed_jobs_not_in_open_list(self):
        self.job.is_open = False
        self.job.save()
        response = self.client.get(reverse("job_list"))
        self.assertNotIn(self.job, response.context["page_obj"])

    def test_closed_jobs_page_shows_only_closed(self):
        closed = Job.objects.create(
            title="Old job", company="X", description="x",
            is_open=False, closed_at=timezone.now(),
        )
        response = self.client.get(reverse("closed_jobs"))
        jobs = list(response.context["page_obj"])
        self.assertIn(closed, jobs)
        self.assertNotIn(self.job, jobs)

    def test_closed_jobs_page_hides_jobs_closed_long_ago(self):
        long_ago = Job.objects.create(
            title="Ancient job", company="X", description="x",
            is_open=False, closed_at=timezone.now() - timedelta(days=45),
        )
        response = self.client.get(reverse("closed_jobs"))
        self.assertNotIn(long_ago, list(response.context["page_obj"]))

    def test_closed_banner_only_for_guests(self):
        Job.objects.create(title="Old job", company="X", description="x", is_open=False)

        response = self.client.get(reverse("job_list"))
        self.assertContains(response, "Sign up</a> to get notified")

        self.client.force_login(self.seeker)
        response = self.client.get(reverse("job_list"))
        self.assertNotContains(response, "Sign up</a> to get notified")

    def test_guest_badge_disappears_after_viewing_closed_jobs(self):
        Job.objects.create(title="Old job", company="X", description="x", is_open=False)

        response = self.client.get(reverse("job_list"))
        self.assertEqual(response.context["new_closed_count"], 1)

        self.client.get(reverse("closed_jobs"))

        response = self.client.get(reverse("job_list"))
        self.assertEqual(response.context["new_closed_count"], 0)

        Job.objects.create(title="Another old job", company="Y", description="y", is_open=False)
        response = self.client.get(reverse("job_list"))
        self.assertEqual(response.context["new_closed_count"], 1)

    def test_guest_redirected_from_closed_job(self):
        self.job.is_open = False
        self.job.save()
        response = self.client.get(reverse("job_detail", args=[self.job.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_signup"), response.url)

    def test_guest_can_open_open_job(self):
        response = self.client.get(reverse("job_detail", args=[self.job.pk]))
        self.assertEqual(response.status_code, 200)

    def test_logged_in_user_can_open_closed_job(self):
        self.job.is_open = False
        self.job.save()
        self.client.force_login(self.seeker)
        response = self.client.get(reverse("job_detail", args=[self.job.pk]))
        self.assertEqual(response.status_code, 200)

    def test_seeker_can_change_application_status(self):
        application = Application.objects.create(user=self.seeker, job=self.job)
        self.client.force_login(self.seeker)

        response = self.client.post(reverse("application_status", args=[application.pk]), {"status": "interview"})

        self.assertEqual(response.status_code, 200)
        application.refresh_from_db()
        self.assertEqual(application.status, "interview")

    def test_cannot_change_someone_elses_application(self):
        application = Application.objects.create(user=self.seeker, job=self.job)
        self.client.force_login(self.employer)

        response = self.client.post(reverse("application_status", args=[application.pk]), {"status": "offer"})

        self.assertEqual(response.status_code, 404)
        application.refresh_from_db()
        self.assertEqual(application.status, "applied")

    def test_unknown_status_is_ignored(self):
        application = Application.objects.create(user=self.seeker, job=self.job)
        self.client.force_login(self.seeker)

        self.client.post(reverse("application_status", args=[application.pk]), {"status": "hacked"})

        application.refresh_from_db()
        self.assertEqual(application.status, "applied")

    def test_week_filter(self):
        old = Job.objects.create(
            title="Old job", company="A", description="x",
            created_at=timezone.make_aware(datetime(2026, 10, 20, 12, 0)),
        )
        response = self.client.get(reverse("job_list"), {"week": "2026-10-19"})
        jobs = list(response.context["page_obj"])
        self.assertIn(old, jobs)
        self.assertNotIn(self.job, jobs)

    def test_apply_records_application_and_redirects(self):
        self.job.url = "https://example.com/apply"
        self.job.save()
        self.client.force_login(self.seeker)

        response = self.client.get(reverse("job_apply", args=[self.job.pk]))
        self.client.get(reverse("job_apply", args=[self.job.pk]))

        self.assertRedirects(response, "https://example.com/apply", fetch_redirect_response=False)
        self.assertEqual(Application.objects.filter(user=self.seeker, job=self.job).count(), 1)

    def test_guest_apply_redirects_without_record(self):
        self.job.url = "https://example.com/apply"
        self.job.save()

        response = self.client.get(reverse("job_apply", args=[self.job.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Application.objects.exists())

    @patch("jobs.forms.geocode", return_value={"name": "Bratislava", "lat": 48.14, "lon": 17.10})
    def test_employer_can_create_job(self, mock_geocode):
        self.client.force_login(self.employer)
        response = self.client.post(reverse("job_create"), {
            "title": "Data Analyst",
            "company": "InsightLab",
            "location": "bratislava",
            "work_mode": "onsite",
            "category": "data_analyst",
            "level": "junior",
            "job_type": "full_time",
            "description": "Analyze data with SQL and Excel.",
        })
        self.assertEqual(response.status_code, 302)
        new_job = Job.objects.get(title="Data Analyst")
        self.assertEqual(new_job.owner, self.employer)
        self.assertEqual(new_job.location, "Bratislava")
        self.assertEqual(new_job.latitude, 48.14)
        self.assertEqual(new_job.salary_currency, "EUR")

    @patch("jobs.forms.geocode", return_value={"name": "Praha", "lat": 50.08, "lon": 14.43, "country": "CZ"})
    def test_employer_can_post_salary_in_czk(self, mock_geocode):
        ExchangeRate.objects.create(currency="CZK", per_eur="25.00")
        self.client.force_login(self.employer)

        response = self.client.post(reverse("job_create"), {
            "title": "Python Developer", "company": "PragueSoft", "location": "Praha",
            "work_mode": "onsite", "category": "backend", "level": "junior", "job_type": "full_time",
            "salary_min": 60000, "salary_max": 75000, "salary_currency": "CZK", "salary_period": "month",
            "description": "Django.",
        })

        self.assertEqual(response.status_code, 302)
        job = Job.objects.get(company="PragueSoft")
        self.assertEqual(job.salary_eur_max, 3000)
        self.assertEqual(job.country, "CZ")

    @patch("jobs.forms.geocode", return_value={"name": "Bratislava", "lat": 48.14, "lon": 17.10, "country": "SK"})
    def test_unrealistic_salary_is_rejected(self, mock_geocode):
        self.client.force_login(self.employer)

        response = self.client.post(reverse("job_create"), {
            "title": "Dev", "company": "X", "location": "Bratislava",
            "work_mode": "onsite", "category": "backend", "level": "junior", "job_type": "full_time",
            "salary_max": 90000, "salary_currency": "EUR", "salary_period": "month",
            "description": "x",
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn("salary_max", response.context["form"].errors)

    def test_owner_can_edit_job(self):
        self.client.force_login(self.employer)
        response = self.client.get(reverse("job_update", args=[self.job.pk]))
        self.assertEqual(response.status_code, 200)

    def test_other_employer_cannot_edit_job(self):
        self.client.force_login(self.other_employer)
        response = self.client.get(reverse("job_update", args=[self.job.pk]))
        self.assertEqual(response.status_code, 404)

    def test_other_employer_cannot_delete_job(self):
        self.client.force_login(self.other_employer)
        response = self.client.post(reverse("job_delete", args=[self.job.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Job.objects.filter(pk=self.job.pk).exists())

    @patch("jobs.forms.geocode", return_value=None)
    def test_unknown_location_is_rejected(self, mock_geocode):
        self.client.force_login(self.employer)
        response = self.client.post(reverse("job_create"), {
            "title": "Backend Developer",
            "company": "CodeWave",
            "location": "Asdfghjkl",
            "work_mode": "onsite",
            "category": "backend",
            "level": "junior",
            "job_type": "full_time",
            "description": "Build APIs with Django.",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("location", response.context["form"].errors)

    def test_remote_job_without_location_is_ok(self):
        self.client.force_login(self.employer)
        response = self.client.post(reverse("job_create"), {
            "title": "Remote Developer",
            "company": "CodeWave",
            "location": "",
            "work_mode": "remote",
            "category": "backend",
            "level": "junior",
            "job_type": "full_time",
            "description": "Build APIs with Django.",
        })
        self.assertEqual(response.status_code, 302)

    def test_htmx_request_returns_only_results(self):
        response = self.client.get(reverse("job_list"), HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(response, "jobs/_job_results.html")
        self.assertTemplateNotUsed(response, "base.html")

    def test_normal_request_returns_full_page(self):
        response = self.client.get(reverse("job_list"))
        self.assertTemplateUsed(response, "jobs/job_list.html")
        self.assertTemplateUsed(response, "base.html")


# =====================================================================
# Filter ago, statistics
# =====================================================================

class AgoFilterTests(TestCase):

    def check(self, delta, expected):
        result = ago(timezone.now() - delta).replace("\xa0", " ")
        self.assertEqual(result, expected)

    def test_just_now(self):
        self.check(timedelta(seconds=10), "just now")

    def test_days(self):
        self.check(timedelta(days=3), "3 days ago")

    def test_weeks(self):
        self.check(timedelta(days=15), "2 weeks ago")

    def test_months(self):
        self.check(timedelta(days=70), "2 months ago")

    def test_years(self):
        self.check(timedelta(days=800), "2 years ago")


class StatsMonthGroupingTests(TestCase):
    class StatsMonthGroupingTests(TestCase):

        def test_past_month_is_grouped(self):
            last_month = (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(day=10)
            for day in (last_month, last_month + timedelta(days=7)):
                Job.objects.create(
                    title=f"Job {day}", company="A", description="x",
                    created_at=timezone.make_aware(datetime.combine(day, datetime.min.time())),
                )

            response = self.client.get(reverse("job_stats"))
            month = next(m for m in response.context["months"] if m["start"].month == last_month.month)

            self.assertEqual(month["total"], 2)
            self.assertFalse(month["is_current"])


# =====================================================================
# Countries
# =====================================================================

class CountryDetectionTests(TestCase):

    def test_detects_by_country_and_city(self):
        self.assertEqual(detect_country("Berlin, Germany"), "DE")
        self.assertEqual(detect_country("Remote - Wien"), "AT")
        self.assertEqual(detect_country("Košice"), "SK")
        self.assertEqual(detect_country("Praha 5"), "CZ")

    def test_uk_does_not_match_ukraine(self):
        self.assertEqual(detect_country("Kyiv, Ukraine"), "UA")
        self.assertEqual(detect_country("London, UK"), "GB")

    def test_unknown_or_region_returns_empty(self):
        self.assertEqual(detect_country("Europe"), "")
        self.assertEqual(detect_country("Worldwide"), "")
        self.assertEqual(detect_country(""), "")


class CountryFilterTests(TestCase):

    def test_filter_by_country(self):
        sk = Job.objects.create(title="Python Dev", company="A", description="x", country="SK")
        de = Job.objects.create(title="Java Dev", company="B", description="x", country="DE")

        response = self.client.get(reverse("job_list"), {"country": "SK"})
        jobs = list(response.context["page_obj"])

        self.assertIn(sk, jobs)
        self.assertNotIn(de, jobs)

    def test_country_list_has_counts(self):
        Job.objects.create(title="A", company="A", description="x", country="SK")
        Job.objects.create(title="B", company="B", description="x", country="SK")

        response = self.client.get(reverse("job_list"))
        sk = next(c for c in response.context["countries"] if c["code"] == "SK")

        self.assertEqual(sk["total"], 2)
        self.assertEqual(sk["flag"], "🇸🇰")


# =====================================================================
# Currency
# =====================================================================

class CurrencyTests(TestCase):

    def setUp(self):
        ExchangeRate.objects.create(currency="USD", per_eur="1.10")
        ExchangeRate.objects.create(currency="CZK", per_eur="25.00")

    def test_eur_month_stays_the_same(self):
        self.assertEqual(ExchangeRate.to_eur_monthly(3000, "EUR", "month"), 3000)

    def test_usd_per_year(self):
        self.assertEqual(ExchangeRate.to_eur_monthly(66000, "USD", "year"), 5000)

    def test_czk_per_month(self):
        self.assertEqual(ExchangeRate.to_eur_monthly(75000, "CZK", "month"), 3000)

    def test_unknown_currency_returns_none(self):
        self.assertIsNone(ExchangeRate.to_eur_monthly(1000, "XYZ", "month"))

    def test_default_currency_by_country(self):
        self.assertEqual(default_currency("CZ"), "CZK")
        self.assertEqual(default_currency("SK"), "EUR")
        self.assertEqual(default_currency(""), "EUR")

    def test_job_save_calculates_eur(self):
        job = Job.objects.create(
            title="Dev", company="A", description="x",
            salary_min=66000, salary_max=79200, salary_currency="USD", salary_period="year",
        )
        self.assertEqual(job.salary_eur_min, 5000)
        self.assertEqual(job.salary_eur_max, 6000)
        self.assertEqual(job.salary_text, "$66 000 – $79 200 / year")
        self.assertEqual(job.salary_eur_text, "≈ €5 000 – €6 000 / month")

    def test_salary_filter_compares_in_eur(self):
        czk = Job.objects.create(
            title="Prague Dev", company="A", description="x",
            salary_max=75000, salary_currency="CZK",
        )
        eur = Job.objects.create(title="Cheap Dev", company="B", description="x", salary_max=2000)

        response = self.client.get(reverse("job_list"), {"salary_from": "2500"})
        jobs = list(response.context["page_obj"])

        self.assertIn(czk, jobs)
        self.assertNotIn(eur, jobs)


# =====================================================================
# Import: Remotive
# =====================================================================

FAKE_API_RESPONSE = {
    "jobs": [
        {
            "id": 101,
            "title": "Senior Backend Developer",
            "company_name": "CloudNest",
            "description": "<p>Build APIs with <strong>Python</strong> and Django.</p>",
            "candidate_required_location": "Europe",
            "job_type": "full_time",
            "url": "https://remotive.com/jobs/101",
            "publication_date": "2026-11-01T10:00:00",
        },
        {
            "id": 102,
            "title": "Freelance Copywriter",
            "company_name": "WordsCo",
            "description": "Write marketing texts.",
            "candidate_required_location": "Worldwide",
            "job_type": "freelance",
            "url": "https://remotive.com/jobs/102",
            "publication_date": "2026-11-02T10:00:00",
        },
        {
            "id": 103,
            "title": "Junior Frontend Developer",
            "company_name": "PixelCraft",
            "description": "React and TypeScript.",
            "candidate_required_location": "Worldwide",
            "job_type": "internship",
            "url": "http://insecure-site.com/job",
            "publication_date": "2026-11-03T10:00:00",
        },
    ]
}


def fake_response(data):
    response = MagicMock()
    response.json.return_value = data
    response.raise_for_status.return_value = None
    return response


@patch("jobs.importers.requests.get")
class ImportRemotiveTests(TestCase):

    def run_import(self):
        out = StringIO()
        call_command("import_remotive", "--limit", "50", stdout=out)
        return out.getvalue()

    def test_it_jobs_are_imported(self, mock_get):
        mock_get.return_value = fake_response(FAKE_API_RESPONSE)

        self.run_import()

        self.assertEqual(Job.objects.filter(source="remotive").count(), 3)
        job = Job.objects.get(external_id="101")
        self.assertEqual(job.company, "CloudNest")
        self.assertEqual(job.work_mode, "remote")
        self.assertEqual(job.category, "backend")
        self.assertEqual(job.level, "senior")

    def test_non_it_jobs_become_other(self, mock_get):
        mock_get.return_value = fake_response(FAKE_API_RESPONSE)

        self.run_import()

        self.assertEqual(Job.objects.get(external_id="102").category, "other")

    def test_second_run_does_not_create_duplicates(self, mock_get):
        mock_get.return_value = fake_response(FAKE_API_RESPONSE)

        self.run_import()
        self.run_import()

        self.assertEqual(Job.objects.filter(source="remotive").count(), 3)

    def test_html_is_stripped_from_description(self, mock_get):
        mock_get.return_value = fake_response(FAKE_API_RESPONSE)

        self.run_import()

        job = Job.objects.get(external_id="101")
        self.assertNotIn("<p>", job.description)
        self.assertIn("Build APIs with Python and Django.", job.description)

    def test_non_https_url_is_not_saved(self, mock_get):
        mock_get.return_value = fake_response(FAKE_API_RESPONSE)

        self.run_import()

        job = Job.objects.get(external_id="103")
        self.assertEqual(job.url, "")
        self.assertEqual(job.job_type, "internship")
        self.assertEqual(job.level, "junior")

    def test_api_error_does_not_crash(self, mock_get):
        mock_get.side_effect = requests.ConnectionError("API is down")
        err = StringIO()

        call_command("import_remotive", stdout=StringIO(), stderr=err)

        self.assertEqual(Job.objects.filter(source="remotive").count(), 0)
        self.assertIn("Request failed", err.getvalue())


# =====================================================================
# Import: Arbeitnow
# =====================================================================

FAKE_ARBEITNOW = {
    "data": [
        {
            "slug": "junior-python-berlin-1",
            "company_name": "Acme GmbH",
            "title": "Junior Python Developer",
            "description": "<p>Python &amp; Django</p>",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/junior-python-berlin-1",
            "tags": ["Python"],
            "job_types": ["Werkstudent"],
            "location": "Berlin",
            "created_at": 1764000000,
        },
        {
            "slug": "verkaeufer-koeln-2",
            "company_name": "Shop",
            "title": "Verkäufer (m/w/d)",
            "description": "Verkauf im Laden",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/verkaeufer-koeln-2",
            "tags": [],
            "job_types": ["full time"],
            "location": "Köln",
            "created_at": 1764000000,
        },
    ],
    "links": {"next": None},
}


def fake_classify(title, description=""):
    return "not_it_sales" if "Verkäufer" in title else "backend"


class ImportArbeitnowTests(TestCase):

    @patch("jobs.importers.classify_job", side_effect=fake_classify)
    @patch("jobs.importers.requests.get")
    def test_imports_it_jobs_and_skips_others(self, mock_get, mock_classify):
        mock_get.return_value.json.return_value = FAKE_ARBEITNOW

        call_command("import_arbeitnow", stdout=StringIO())

        job = Job.objects.get(source="arbeitnow")
        self.assertEqual(job.title, "Junior Python Developer")
        self.assertEqual(job.description, "Python & Django")
        self.assertEqual(job.job_type, "internship")
        self.assertEqual(job.level, "intern")
        self.assertEqual(job.location, "Berlin")
        self.assertEqual(job.country, "DE")
        self.assertEqual(Job.objects.filter(source="arbeitnow").count(), 1)

    @patch("jobs.importers.classify_job", side_effect=fake_classify)
    @patch("jobs.importers.requests.get")
    def test_second_run_does_not_duplicate(self, mock_get, mock_classify):
        mock_get.return_value.json.return_value = FAKE_ARBEITNOW

        call_command("import_arbeitnow", stdout=StringIO())
        call_command("import_arbeitnow", stdout=StringIO())

        self.assertEqual(Job.objects.filter(source="arbeitnow").count(), 1)


# =====================================================================
# Import: Jobicy
# =====================================================================

FAKE_JOBICY = {
    "jobs": [
        {
            "id": 101,
            "url": "https://jobicy.com/jobs/101-junior-python-developer",
            "jobTitle": "Junior Python Developer",
            "companyName": "Remote &amp; Co",
            "jobIndustry": ["Software Engineering"],
            "jobType": ["full-time"],
            "jobGeo": "Europe",
            "jobLevel": "Junior",
            "jobDescription": "<p>Django &amp; APIs</p>",
            "pubDate": "2026-11-20T10:00:00+00:00",
            "salaryMin": 36000,
            "salaryMax": 48000,
            "salaryCurrency": "EUR",
            "salaryPeriod": "yearly",
        },
        {
            "id": 102,
            "url": "https://jobicy.com/jobs/102-sales",
            "jobTitle": "Sales Representative",
            "companyName": "Shop",
            "jobType": ["full-time"],
            "jobGeo": "Europe",
            "jobLevel": "Any",
            "jobDescription": "Sell things",
            "pubDate": "2026-11-20T10:00:00+00:00",
        },
    ]
}


def fake_classify_jobicy(title, description=""):
    return "not_it_sales" if "Sales" in title else "backend"


class ImportJobicyTests(TestCase):

    @patch("jobs.importers.time.sleep")
    @patch("jobs.importers.classify_job", return_value="backend")
    @patch("jobs.importers.requests.get")
    def test_job_missing_from_feed_is_closed_after_grace_period(self, mock_get, mock_classify, mock_sleep):
        gone = Job.objects.create(
            title="Old Python Dev", company="X", description="x",
            source="jobicy", external_id="999",
            last_seen_at=timezone.now() - timedelta(days=5),
        )
        mock_get.return_value.json.return_value = FAKE_JOBICY

        call_command("import_jobicy", stdout=StringIO())

        gone.refresh_from_db()
        self.assertFalse(gone.is_open)
        self.assertIsNotNone(gone.closed_at)
        self.assertTrue(Job.objects.get(source="jobicy", external_id="101").is_open)

    @patch("jobs.importers.time.sleep")
    @patch("jobs.importers.requests.get")
    def test_failed_import_does_not_close_anything(self, mock_get, mock_sleep):
        job = Job.objects.create(
            title="Python Dev", company="X", description="x",
            source="jobicy", external_id="999",
            last_seen_at=timezone.now() - timedelta(days=5),
        )
        mock_get.side_effect = requests.ConnectionError("down")

        call_command("import_jobicy", stdout=StringIO(), stderr=StringIO())

        job.refresh_from_db()
        self.assertTrue(job.is_open)


# =====================================================================
# Import: Greenhouse, Personio
# =====================================================================

FAKE_GREENHOUSE = {
    "jobs": [
        {
            "id": 1, "title": "Backend Engineer", "location": {"name": "Berlin, Germany"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
            "content": "&lt;p&gt;Python&lt;/p&gt;", "first_published": "2026-11-20T10:00:00Z",
        },
        {
            "id": 2, "title": "Backend Engineer", "location": {"name": "San Francisco, CA"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
            "content": "", "first_published": "2026-11-20T10:00:00Z",
        },
    ]
}

FAKE_PERSONIO = b"""<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
  <position>
    <id>555</id>
    <name>Junior Python Developer</name>
    <office>Vienna</office>
    <employmentType>permanent</employmentType>
    <seniority>entry-level</seniority>
    <schedule>full-time</schedule>
    <createdAt>2026-11-20T10:00:00+00:00</createdAt>
    <jobDescriptions>
      <jobDescription><name>Your tasks</name><value><![CDATA[<p>Build APIs</p>]]></value></jobDescription>
    </jobDescriptions>
  </position>
</workzag-jobs>"""


class ImportCompanyFeedsTests(TestCase):

    def setUp(self):
        CompanyFeed.objects.all().delete()

    @patch("jobs.importers.time.sleep")
    @patch("jobs.importers.classify_job", return_value="backend")
    @patch("jobs.importers.requests.get")
    def test_greenhouse_imports_only_europe(self, mock_get, mock_classify, mock_sleep):
        CompanyFeed.objects.create(name="Acme", ats="greenhouse", slug="acme")
        mock_get.return_value.json.return_value = FAKE_GREENHOUSE

        call_command("import_greenhouse", stdout=StringIO(), stderr=StringIO())

        job = Job.objects.get(source="greenhouse")
        self.assertEqual(job.external_id, "acme-1")
        self.assertEqual(job.company, "Acme")
        self.assertEqual(job.description, "Python")
        self.assertEqual(job.country, "DE")
        self.assertEqual(Job.objects.filter(source="greenhouse").count(), 1)

    @patch("jobs.importers.time.sleep")
    @patch("jobs.importers.classify_job", return_value="backend")
    @patch("jobs.importers.requests.get")
    def test_personio_parses_xml(self, mock_get, mock_classify, mock_sleep):
        CompanyFeed.objects.create(name="Wien GmbH", ats="personio", slug="wien")
        mock_get.return_value.content = FAKE_PERSONIO

        call_command("import_personio", stdout=StringIO(), stderr=StringIO())

        job = Job.objects.get(source="personio")
        self.assertEqual(job.title, "Junior Python Developer")
        self.assertEqual(job.level, "junior")
        self.assertEqual(job.location, "Vienna")
        self.assertEqual(job.country, "AT")
        self.assertEqual(job.url, "https://wien.jobs.personio.de/job/555")
        self.assertIn("Build APIs", job.description)

    @patch("jobs.importers.time.sleep")
    @patch("jobs.importers.requests.get")
    def test_broken_company_does_not_stop_import(self, mock_get, mock_sleep):
        CompanyFeed.objects.create(name="Dead", ats="greenhouse", slug="dead")
        mock_get.side_effect = requests.ConnectionError("404")
        err = StringIO()

        call_command("import_greenhouse", stdout=StringIO(), stderr=err)

        self.assertIn("Dead", err.getvalue())

class LanguageDetectionTests(TestCase):

    def test_english(self):
        text = "We are looking for a Python developer to join our team. You will work with Django and the API."
        self.assertEqual(detect_language(text), "en")

    def test_german(self):
        text = "Wir suchen einen Entwickler für unser Team. Du arbeitest mit Python und die Kunden sind bei uns zufrieden."
        self.assertEqual(detect_language(text), "de")

    def test_slovak(self):
        text = "Hľadáme vývojára, ktorý sa pridá k nášmu tímu. Pracovať budeš s Pythonom alebo Javou, sme flexibilní pri práci z domu."
        self.assertEqual(detect_language(text), "sk")

    def test_too_short_returns_empty(self):
        self.assertEqual(detect_language("Python Developer"), "")
        self.assertEqual(detect_language(""), "")


class EnglishOnlyFilterTests(TestCase):

    def test_english_only_filter(self):
        en = Job.objects.create(
            title="Backend Developer", company="A",
            description="We are looking for a developer to join our team. You will work with the API.",
        )
        de = Job.objects.create(
            title="Backend Entwickler", company="B",
            description="Wir suchen einen Entwickler für unser Team. Du arbeitest mit Python und die Kunden.",
        )

        response = self.client.get(reverse("job_list"), {"english_only": "1"})
        jobs = list(response.context["page_obj"])

        self.assertEqual(en.language, "en")
        self.assertIn(en, jobs)
        self.assertNotIn(de, jobs)

class ModerationTests(TestCase):

    def setUp(self):
        self.employer = User.objects.create_user(username="boss", password="pass12345")
        self.profile = Profile.objects.create(user=self.employer, role="employer")

    def post_job(self, description="Build APIs with Django."):
        self.client.force_login(self.employer)
        return self.client.post(reverse("job_create"), {
            "title": "Backend Developer", "company": "Acme", "location": "",
            "work_mode": "remote", "category": "backend", "level": "junior",
            "job_type": "full_time", "description": description,
        })

    def test_new_employer_job_goes_to_review(self):
        self.post_job()
        job = Job.objects.get(company="Acme")
        self.assertEqual(job.status, "pending")

        self.client.logout()
        response = self.client.get(reverse("job_list"))
        self.assertNotIn(job, list(response.context["page_obj"]))

    def test_trusted_employer_job_is_published(self):
        self.profile.is_trusted = True
        self.profile.save()
        self.post_job()
        self.assertEqual(Job.objects.get(company="Acme").status, "approved")

    def test_suspicious_text_goes_to_review_even_if_trusted(self):
        self.profile.is_trusted = True
        self.profile.save()
        self.post_job("Pay the training fee and contact us on Telegram.")
        self.assertEqual(Job.objects.get(company="Acme").status, "pending")

    def test_owner_sees_own_pending_job_others_get_404(self):
        self.post_job()
        job = Job.objects.get(company="Acme")

        response = self.client.get(reverse("job_detail", args=[job.pk]))
        self.assertEqual(response.status_code, 200)

        self.client.logout()
        response = self.client.get(reverse("job_detail", args=[job.pk]))
        self.assertEqual(response.status_code, 404)

    def test_suspicious_patterns(self):
        job = Job(title="Dev", company="X", description="Write to us on WhatsApp", url="")
        self.assertTrue(looks_suspicious(job))
        job.description = "Python, Django, PostgreSQL"
        self.assertFalse(looks_suspicious(job))

from django.test import RequestFactory
from django.views.defaults import server_error


class ErrorPagesTests(TestCase):

    def test_404_uses_custom_template(self):
        response = self.client.get("/this-page-does-not-exist/")

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertContains(response, "gnawed away", status_code=404)

    def test_403_for_seeker_on_employer_page(self):
        seeker = User.objects.create_user(username="s", password="pass12345")
        Profile.objects.create(user=seeker, role="seeker")
        self.client.force_login(seeker)

        response = self.client.get(reverse("job_create"))

        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "employer accounts", status_code=403)

    def test_500_page_renders_without_database(self):
        request = RequestFactory().get("/")

        response = server_error(request)

        self.assertEqual(response.status_code, 500)
        self.assertIn(b"Something went wrong", response.content)