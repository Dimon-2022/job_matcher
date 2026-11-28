from django.utils.dateparse import parse_datetime

from jobs.models import CURRENCY_CHOICES

from jobs.importers import BaseImportCommand, guess_level

API_URL = "https://jobicy.com/api/v2/remote-jobs"
INDUSTRIES = ["engineering", "data-science"]

JOB_TYPE_MAP = {
    "full-time": "full_time",
    "part-time": "part_time",
    "internship": "internship",
    "contract": "freelance",
}

SUPPORTED_CURRENCIES = {code for code, _ in CURRENCY_CHOICES}
PERIOD_MAP = {"yearly": "year", "monthly": "month"}


def map_job_type(job_types):
    for value in job_types or []:
        if value.lower() in JOB_TYPE_MAP:
            return JOB_TYPE_MAP[value.lower()]
    return "full_time"


def map_level(job_level, title):
    level = (job_level or "").lower()
    if "intern" in level:
        return "intern"
    if "junior" in level or "entry" in level:
        return "junior"
    if "mid" in level:
        return "middle"
    if "lead" in level:
        return "lead"
    if "senior" in level:
        return "senior"
    return guess_level(title)


def parse_salary(item):
    currency = (item.get("salaryCurrency") or "").upper()
    period = PERIOD_MAP.get(item.get("salaryPeriod"))
    if currency not in SUPPORTED_CURRENCIES or not period:
        return None, None, None, None
    to_int = lambda value: int(value) if value else None
    return to_int(item.get("salaryMin")), to_int(item.get("salaryMax")), currency, period


class Command(BaseImportCommand):
    help = "Import remote IT jobs in Europe from Jobicy"
    source = "jobicy"
    default_limit = 100

    def fetch(self, limit):
        for i, industry in enumerate(INDUSTRIES):
            if i:
                self.pause()
            data = self.get_json(API_URL, {"count": limit, "geo": "europe", "industry": industry})
            yield from data.get("jobs", [])

    def parse(self, item):
        title = item.get("jobTitle") or ""
        salary_min, salary_max, currency, period = parse_salary(item)
        return {
            "external_id": item["id"],
            "title": title,
            "company": item.get("companyName"),
            "description": item.get("jobDescription"),
            "level": map_level(item.get("jobLevel"), title),
            "job_type": map_job_type(item.get("jobType")),
            "location": item.get("jobGeo"),
            "work_mode": "remote",
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_currency": currency,
            "salary_period": period,
            "url": item.get("url"),
            "created_at": parse_datetime(item.get("pubDate") or ""),
        }