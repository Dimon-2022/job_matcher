import requests
from django import forms

from .models import ExchangeRate, Job
from .services import geocode

MAX_SALARY_EUR_MONTHLY = 50000
SALARY_STEP = 100


class JobForm(forms.ModelForm):
    class Meta:
        model = Job
        fields = [
            "title", "company", "location", "work_mode",
            "category", "level", "job_type",
            "salary_min", "salary_max", "salary_currency", "salary_period",
            "url", "description",
        ]
        widgets = {
            "salary_min": forms.NumberInput(attrs={"step": SALARY_STEP, "min": 0}),
            "salary_max": forms.NumberInput(attrs={"step": SALARY_STEP, "min": 0}),
            "url": forms.URLInput(attrs={"placeholder": "https://company.com/careers/job"}),
            "description": forms.Textarea(attrs={"rows": 6}),
        }
        labels = {
            "salary_min": "Salary from",
            "salary_max": "Salary to",
            "salary_currency": "Currency",
            "salary_period": "Per",
            "url": "Link to the original job posting",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["salary_currency"].required = False
        self.fields["salary_period"].required = False

    def clean_salary_min(self):
        return self._check_salary(self.cleaned_data.get("salary_min"))

    def clean_salary_max(self):
        return self._check_salary(self.cleaned_data.get("salary_max"))

    def _check_salary(self, value):
        if value is not None and value % SALARY_STEP != 0:
            raise forms.ValidationError(f"Salary must be a multiple of {SALARY_STEP}.")
        return value

    def clean_salary_currency(self):
        return self.cleaned_data.get("salary_currency") or "EUR"

    def clean_salary_period(self):
        return self.cleaned_data.get("salary_period") or "month"

    def clean(self):
        cleaned_data = super().clean()
        salary_min = cleaned_data.get("salary_min")
        salary_max = cleaned_data.get("salary_max")
        work_mode = cleaned_data.get("work_mode")
        location = cleaned_data.get("location")

        if salary_min is not None and salary_max is not None and salary_min > salary_max:
            self.add_error("salary_max", "Maximum salary must be greater than or equal to minimum.")

        top = salary_max or salary_min
        if top:
            eur = ExchangeRate.to_eur_monthly(
                top,
                cleaned_data.get("salary_currency") or "EUR",
                cleaned_data.get("salary_period") or "month",
            )
            if eur is not None and eur > MAX_SALARY_EUR_MONTHLY:
                self.add_error("salary_max", "This looks unrealistically high. Check the currency and period.")

        if work_mode != "remote" and not location:
            self.add_error("location", "Location is required for on-site and hybrid jobs.")

        if location:
            try:
                place = geocode(location)
            except requests.RequestException:
                self.add_error("location", "Could not verify the location right now. Please try again later.")
                return cleaned_data

            if place is None:
                self.add_error("location", "We couldn't find this location. Check the spelling.")
            else:
                cleaned_data["location"] = place["name"]
                self.instance.latitude = place["lat"]
                self.instance.longitude = place["lon"]
                self.instance.country = place.get("country", "")
        else:
            self.instance.latitude = None
            self.instance.longitude = None
            self.instance.country = ""

        return cleaned_data