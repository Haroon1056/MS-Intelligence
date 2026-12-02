from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.clients.models import Client

from .models import (
    StaffProfile,
    StaffAlias,
    ClientAssignment,
    normalize_staff_name,
)

from .services import validate_assignment_overlap


User = get_user_model()


class StaffProfileForm(forms.ModelForm):

    class Meta:

        model = StaffProfile

        fields = (
            "user",
            "display_name",
            "job_title",
            "status",
            "joined_on",
            "notes",
        )

        labels = {

            "user": "Existing backlinker account",

            "display_name": "Staff display name",

            "joined_on": "Joining date",

        }

        widgets = {

            "joined_on": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date"},
            ),

            "notes": forms.Textarea(
                attrs={"rows": 4},
            ),

        }

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        if self.instance.pk:

            self.fields["user"].queryset = (
                User.objects.filter(
                    pk=self.instance.user_id,
                )
            )

            self.fields["user"].disabled = True

        else:

            self.fields["user"].queryset = (
                User.objects.filter(

                    role="backlinker",

                    is_staff=False,

                    is_superuser=False,

                    staff_profile__isnull=True,

                ).order_by("email")
            )

    def clean_display_name(self):

        name = self.cleaned_data["display_name"]

        return " ".join(name.split())


class StaffAliasForm(forms.ModelForm):

    class Meta:

        model = StaffAlias

        fields = ("label",)

        labels = {
            "label": "Name recorded in Google Sheets",
        }

        widgets = {

            "label": forms.TextInput(
                attrs={
                    "placeholder": "Enter exact staff name from sheet",
                },
            ),
        }

    def clean_label(self):

        label = " ".join(
            self.cleaned_data["label"].split()
        )

        normalized = normalize_staff_name(label)

        if not normalized or len(normalized) > 512:

            raise forms.ValidationError(
                "Enter a valid staff name."
            )

        if "@" in normalized:

            raise forms.ValidationError(
                "Use the staff name, not an email address."
            )

        if StaffAlias.objects.filter(

            normalized_name=normalized

        ).exists():

            raise forms.ValidationError(
                "This alias is already registered."
            )

        return label


class ClientAssignmentForm(forms.ModelForm):

    class Meta:

        model = ClientAssignment

        fields = (

            "client",

            "starts_on",

            "ends_on",

            "enabled",

            "notes",

        )

        labels = {

            "starts_on": "Assignment start date",

            "ends_on": "Assignment end date",

            "enabled": "Assignment access enabled",

        }

        widgets = {

            "starts_on": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date"},
            ),

            "ends_on": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date"},
            ),

            "notes": forms.Textarea(
                attrs={"rows": 3},
            ),

        }

    def __init__(self, *args, staff, **kwargs):

        self.staff = staff

        super().__init__(*args, **kwargs)

        clients = Client.objects.exclude(
            status=Client.Status.ARCHIVED,
        )

        if self.instance.pk:

            clients = Client.objects.filter(

                Q(pk=self.instance.client_id)

                | ~Q(status=Client.Status.ARCHIVED)

            )

            self.fields["client"].disabled = True

            self.fields["starts_on"].disabled = True

        self.fields["client"].queryset = (
            clients.order_by("name")
        )

        self.fields["ends_on"].help_text = (
            "Leave blank for an open-ended assignment."
        )

    def clean(self):

        cleaned = super().clean()

        client = cleaned.get("client")

        starts_on = cleaned.get("starts_on")

        ends_on = cleaned.get("ends_on")

        enabled = cleaned.get("enabled", False)

        if not client or not starts_on:

            return cleaned

        if ends_on and ends_on < starts_on:

            self.add_error(
                "ends_on",
                "End date cannot precede start date.",
            )

            return cleaned

        if enabled and client.status == Client.Status.ARCHIVED:

            self.add_error(
                "enabled",
                "An archived client cannot receive an enabled assignment.",
            )

        if enabled and not self.staff.is_operational:

            self.add_error(
                "enabled",
                "Activate the staff account and profile first.",
            )

        duplicates = ClientAssignment.objects.filter(

            staff=self.staff,

            client=client,

            starts_on=starts_on,

        )

        if self.instance.pk:

            duplicates = duplicates.exclude(
                pk=self.instance.pk,
            )

        if duplicates.exists():

            self.add_error(
                "starts_on",
                "An assignment with this start date already exists.",
            )

        validate_assignment_overlap(

            staff=self.staff,

            client=client,

            starts_on=starts_on,

            ends_on=ends_on,

            assignment_id=self.instance.pk,

            enabled=enabled,

        )

        return cleaned