from django import forms
from django.conf import settings

from .models import SourceConfig
from .google_api import is_permitted_tab, RESERVED_TABS
from .google_api import normalize_tab_title

class SourceConfigForm(forms.ModelForm):

    class Meta:
        model = SourceConfig

        fields = (
            "enabled",
            "worksheet_names",
            "header_row",
            "header_overrides",
        )

        labels = {
            "enabled": "Enable source synchronisation",
            "worksheet_names": "Specific worksheets (optional)",
            "header_row": "Column heading row",
            "header_overrides": "Advanced header settings",
        }

        widgets = {
            "worksheet_names": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": (
                        "Leave blank for automatic detection"
                    ),
                }
            ),
            "header_overrides": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": '{"2025 Backlinks": 3}',
                }
            ),
        }

    def clean_worksheet_names(self):
        raw = self.cleaned_data.get("worksheet_names", "")

        names = [
            line.strip()
            for line in raw.splitlines()
            if line.strip()
        ]

        if len(names) > settings.SHEETS_MAX_TABS:
            raise forms.ValidationError(
                "Too many worksheets selected."
            )

        if len(names) != len(set(names)):
            raise forms.ValidationError(
                "Remove duplicate worksheet names."
            )

        for name in names:
            if normalize_tab_title(name) in RESERVED_TABS:
                raise forms.ValidationError(
                    "Reserved non-backlink worksheets cannot "
                    "be selected here."
                )

            if len(name) > 100:
                raise forms.ValidationError(
                    "Worksheet names cannot exceed 100 characters."
                )

        return "\n".join(names)

    def clean_header_overrides(self):
        value = self.cleaned_data.get("header_overrides")

        if value is None:
            return {}

        if not isinstance(value, dict):
            raise forms.ValidationError(
                "Enter worksheet names and row numbers as JSON."
            )

        if len(value) > settings.SHEETS_MAX_TABS:
            raise forms.ValidationError(
                "Too many header overrides."
            )

        for title, row in value.items():
            if type(row) is not int or not 1 <= row <= 100:
                raise forms.ValidationError(
                    "Header rows must be whole numbers from 1 to 100."
                )

        return value

    def clean(self):
        cleaned = super().clean()

        names = tuple(
            cleaned.get("worksheet_names", "").splitlines()
        )

        for title in cleaned.get("header_overrides", {}):
            if not is_permitted_tab(title, names):
                self.add_error(
                    "header_overrides",
                    "An override refers to a worksheet "
                    "that is not selected or recognised.",
                )
                break

        return cleaned