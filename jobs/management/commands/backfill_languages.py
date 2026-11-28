from django.core.management.base import BaseCommand

from jobs.language import detect_language
from jobs.models import Job


class Command(BaseCommand):
    help = "Detect posting language for jobs that don't have one yet"

    def handle(self, *args, **options):
        updated = 0
        for job in Job.objects.filter(language="").only("pk", "title", "description"):
            code = detect_language(f"{job.title} {job.description}")
            if code:
                Job.objects.filter(pk=job.pk).update(language=code)
                updated += 1
        self.stdout.write(self.style.SUCCESS(f"Updated {updated} jobs"))