from django import forms

from .models import (
    Client,
    ClientNAP,
    TargetKeyword,
    MonthlyAllocation,
)

class ClientForm(forms.ModelForm):

    class Meta:

        model = Client

        fields = (
            "name",
            "website",
            "industry",
            "country",
            "state",
            "city",
            "status",
            "campaign_start",
            "standard_monthly_allocation",
            "source_sheet_url",
            "notes",
        )

        labels = {
            "name": "Client / Business name",
            "website": "Business website",
            "source_sheet_url": "Google Sheets tracking URL",
        }

        widgets = {

            "campaign_start": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date"},
            ),

            "notes": forms.Textarea(
                attrs={"rows": 4},
            ),

            "name": forms.TextInput(
                attrs={"placeholder": "e.g. Jaguar Plumbing"},
            ),

            "industry": forms.TextInput(
                attrs={"placeholder": "e.g. Plumbing Services"},
            ),

            "city": forms.TextInput(
                attrs={"placeholder": "e.g. Sydney"},
            ),

            "website": forms.URLInput(
                attrs={"placeholder": "https://example.com.au/"},
            ),

            "source_sheet_url": forms.URLInput(
                attrs={
                    "placeholder": (
                        "https://docs.google.com/spreadsheets/d/..."
                    ),
                },
            ),
        }

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["status"].choices = [
            (Client.Status.ACTIVE, "Active"),
            (Client.Status.PAUSED, "Paused"),
        ]

    def clean_name(self):

        name = self.cleaned_data["name"].strip()

        duplicates = Client.objects.filter(
            name__iexact=name,
        )

        if self.instance.pk:
            duplicates = duplicates.exclude(
                pk=self.instance.pk,
            )

        if duplicates.exists():

            raise forms.ValidationError(
                "A client with this name already exists."
            )

        return name

class ClientNAPForm(forms.ModelForm):

    class Meta:

        model = ClientNAP

        fields = (
            "business_name",
            "address_visibility",
            "public_address",
            "service_area",
            "phone",
            "website",
            "business_email",
        )

        widgets = {

            "public_address": forms.Textarea(
                attrs={"rows": 3},
            ),

            "phone": forms.TextInput(
                attrs={"placeholder": "+61"},
            ),
        }

    def clean(self):

        cleaned = super().clean()

        if (
            cleaned.get("address_visibility")
            == ClientNAP.AddressVisibility.SERVICE_AREA
            and cleaned.get("public_address")
        ):

            self.add_error(
                "public_address",
                (
                    "Leave the public address blank for "
                    "a hidden-address service-area business."
                ),
            )

        return cleaned

class TargetKeywordForm(forms.ModelForm):

    class Meta:

        model = TargetKeyword

        fields = (
            "keyword",
            "target_url",
            "is_active",
        )

        widgets = {

            "keyword": forms.TextInput(
                attrs={"placeholder": "Plumber Greenwich"},
            ),

            "target_url": forms.URLInput(
                attrs={"placeholder": "https://example.com.au/"},
            ),
        }

    def __init__(self, *args, client, **kwargs):

        self.client = client

        super().__init__(*args, **kwargs)

    def clean(self):

        cleaned = super().clean()

        keyword = cleaned.get("keyword")
        target_url = cleaned.get("target_url")

        if keyword and target_url:

            duplicates = TargetKeyword.objects.filter(
                client=self.client,
                keyword__iexact=keyword.strip(),
                target_url=target_url,
            )

            if self.instance.pk:

                duplicates = duplicates.exclude(
                    pk=self.instance.pk,
                )

            if duplicates.exists():

                self.add_error(
                    "keyword",
                    "This keyword and URL already exist.",
                )

        return cleaned

class MonthField(forms.DateField):

    def __init__(self, *args, **kwargs):

        kwargs.setdefault(
            "input_formats",
            ["%Y-%m"],
        )

        kwargs.setdefault(
            "widget",
            forms.DateInput(
                format="%Y-%m",
                attrs={"type": "month"},
            ),
        )

        super().__init__(*args, **kwargs)

    def clean(self, value):

        value = super().clean(value)

        if value:

            if value.day != 1:

                raise forms.ValidationError(
                    "Select a valid reporting month."
                )

            if not 2000 <= value.year <= 2100:

                raise forms.ValidationError(
                    "Reporting year must be between 2000 and 2100."
                )

        return value

class MonthlyAllocationForm(forms.ModelForm):

    month = MonthField()

    class Meta:

        model = MonthlyAllocation

        fields = (
            "month",
            "target_links",
            "notes",
        )

        labels = {
            "target_links": "Approved backlink allocation",
        }

        widgets = {

            "notes": forms.Textarea(
                attrs={"rows": 3},
            ),
        }

    def __init__(self, *args, client, **kwargs):

        self.client = client

        super().__init__(*args, **kwargs)

        if self.instance.pk:

            self.fields["month"].disabled = True

    def clean_month(self):

        month = self.cleaned_data["month"]

        existing = MonthlyAllocation.objects.filter(
            client=self.client,
            month=month,
        )

        if self.instance.pk:

            existing = existing.exclude(
                pk=self.instance.pk,
            )

        if existing.exists():

            raise forms.ValidationError(
                "An allocation already exists for this month."
            )

        return month

class CampaignPlanForm(forms.Form):

    start_month = MonthField(
        label="First campaign month",
    )

    standard_links = forms.IntegerField(
        min_value=1,
        max_value=100000,
        label="Standard monthly backlink allocation",
    )