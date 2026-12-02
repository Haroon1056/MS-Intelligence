from django import forms

from django.contrib.auth.forms import (
    AuthenticationForm,
    UserCreationForm,
)

from .models import User

class WorkLoginForm(AuthenticationForm):

    username = forms.EmailField(
        max_length=254,
        label="Work email",
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "name@marketingsweet.com.au",
                "autofocus": True,
            }
        ),
    )

    remember_me = forms.BooleanField(
        required=False,
        label="Remember me",
    )

    def clean_username(self):

        return self.cleaned_data["username"].strip().lower()

class ManagedUserCreateForm(UserCreationForm):

    class Meta:

        model = User

        fields = (
            "email",
            "first_name",
            "last_name",
            "role",
        )

    def __init__(self, *args, actor, **kwargs):

        super().__init__(*args, **kwargs)

        if not actor.is_superuser:

            self.fields["role"].choices = [
                choice
                for choice in User.Role.choices
                if choice[0] != User.Role.ADMIN
            ]

    def clean_email(self):

        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(
            email__iexact=email
        ).exists():

            raise forms.ValidationError(
                "An account with this email already exists."
            )

        return email

class ManagedUserEditForm(forms.ModelForm):

    class Meta:

        model = User

        fields = (
            "first_name",
            "last_name",
            "role",
            "is_active",
        )

    def __init__(self, *args, actor, **kwargs):

        super().__init__(*args, **kwargs)

        if not actor.is_superuser:

            self.fields["role"].choices = [
                choice
                for choice in User.Role.choices
                if choice[0] != User.Role.ADMIN
            ]

class ProfileForm(forms.ModelForm):

    class Meta:

        model = User

        fields = (
            "first_name",
            "last_name",
        )