from django.contrib import admin

from .models import (
    SourceConfig,
    SyncRun,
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


@admin.register(SourceConfig)
class SourceConfigAdmin(ReadOnlyAdmin):

    list_display = (

        "client",

        "enabled",

        "header_row",

        "updated_at",

    )

    list_filter = ("enabled",)


@admin.register(SyncRun)
class SyncRunAdmin(ReadOnlyAdmin):

    list_display = (

        "client",

        "status",

        "started_at",

        "finished_at",

    )

    list_filter = ("status",)

    exclude = (

        "summary",

        "source_signature",

    )