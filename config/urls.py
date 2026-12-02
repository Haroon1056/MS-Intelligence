from django.contrib import admin
from django.urls import include, path


admin.site.site_header = (
    "Marketing Sweet Administration"
)

admin.site.site_title = "Marketing Sweet"

admin.site.index_title = (
    "Platform Administration"
)


urlpatterns = [

    path(
        "admin/",
        admin.site.urls,
    ),

    path(
        "accounts/",
        include("apps.accounts.urls"),
    ),

    path(
        "clients/",
        include("apps.clients.urls"),
    ),

    path(
        "staff/",
        include("apps.staff.urls"),
    ),

    path(
        "sources/",
        include("apps.sources.urls"),
    ),

    path(
        "",
        include("apps.core.urls"),
    ),

    path(
        "backlinks/",
        include("apps.backlinks.urls"),
    ),

]