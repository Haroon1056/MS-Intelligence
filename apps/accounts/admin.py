from django.contrib import admin

from django.contrib.auth.admin import UserAdmin

from django.contrib.auth.forms import (
    UserCreationForm,
    UserChangeForm,
)

from .models import User

class TechnicalCreateForm(UserCreationForm):

    class Meta:

        model = User

        fields = ("email", "role")

class TechnicalChangeForm(UserChangeForm):

    class Meta:

        model = User

        fields = "__all__"

@admin.register(User)
class TechnicalUserAdmin(UserAdmin):

    form = TechnicalChangeForm

    add_form = TechnicalCreateForm

    ordering = ("email",)

    list_display = (
        "email",
        "first_name",
        "last_name",
        "role",
        "is_active",
        "is_staff",
        "is_superuser",
    )

    list_filter = (
        "role",
        "is_active",
        "is_staff",
        "is_superuser",
    )

    search_fields = (
        "email",
        "first_name",
        "last_name",
    )

    fieldsets = (

        (
            None,
            {
                "fields": (
                    "email",
                    "password",
                )
            },
        ),

        (
            "Personal information",
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "role",
                )
            },
        ),

        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),

        (
            "Important dates",
            {
                "fields": (
                    "last_login",
                    "date_joined",
                )
            },
        ),

    )

    add_fieldsets = (

        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "role",
                    "password1",
                    "password2",
                ),
            },
        ),

    )

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser