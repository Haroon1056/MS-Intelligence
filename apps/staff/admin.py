from django.contrib import admin

from .models import (
    StaffProfile,
    StaffAlias,
    ClientAssignment,
    StaffEvent,
)


class ReadOnlyAdmin(admin.ModelAdmin):

    def has_module_permission(self, request):

        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):

        return request.user.is_superuser

    def has_add_permission(self, request):

        return False

    def has_change_permission(self, request, obj=None):

        return False

    def has_delete_permission(self, request, obj=None):

        return False


@admin.register(StaffProfile)
class StaffProfileAdmin(ReadOnlyAdmin):

    list_display = (

        "display_name",

        "user",

        "status",

        "joined_on",

    )

    search_fields = (

        "display_name",

        "user__email",

    )

    list_filter = ("status",)


@admin.register(StaffAlias)
class StaffAliasAdmin(ReadOnlyAdmin):

    list_display = (

        "label",

        "staff",

        "is_active",

    )


@admin.register(ClientAssignment)
class ClientAssignmentAdmin(ReadOnlyAdmin):

    list_display = (

        "staff",

        "client",

        "starts_on",

        "ends_on",

        "enabled",

    )


@admin.register(StaffEvent)
class StaffEventAdmin(ReadOnlyAdmin):

    list_display = (

        "staff",

        "action",

        "actor",

        "created_at",

    )