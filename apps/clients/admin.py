from django.contrib import admin

from .models import (
    Client,
    ClientNAP,
    TargetKeyword,
    MonthlyAllocation,
    ClientEvent,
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

@admin.register(Client)
class ClientAdmin(ReadOnlyAdmin):

    list_display = (
        "name",
        "industry",
        "state",
        "status",
        "standard_monthly_allocation",
        "updated_at",
    )

    search_fields = (
        "name",
        "website",
        "industry",
    )

    list_filter = (
        "status",
        "state",
        "industry",
    )

@admin.register(ClientNAP)
class ClientNAPAdmin(ReadOnlyAdmin):

    list_display = (
        "client",
        "business_name",
        "approved_at",
    )

@admin.register(TargetKeyword)
class TargetKeywordAdmin(ReadOnlyAdmin):

    list_display = (
        "client",
        "keyword",
        "target_url",
        "is_active",
    )

    list_filter = (
        "is_active",
    )

@admin.register(MonthlyAllocation)
class MonthlyAllocationAdmin(ReadOnlyAdmin):

    list_display = (
        "client",
        "month",
        "target_links",
        "source",
    )

@admin.register(ClientEvent)
class ClientEventAdmin(ReadOnlyAdmin):

    list_display = (
        "client",
        "action",
        "actor",
        "created_at",
    )