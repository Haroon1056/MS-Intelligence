from django.urls import path

from . import views


app_name = "sources"


urlpatterns = [
    path("attach-tracking/", views.attach_tracking_workbooks, name="attach_tracking"),
    path("<int:pk>/worksheets/", views.worksheets, name="worksheets"),

    path(
        "",
        views.source_list,
        name="list",
    ),

    path(
        "<int:pk>/",
        views.source_detail,
        name="detail",
    ),

    path(
        "<int:pk>/configure/",
        views.source_configure,
        name="configure",
    ),

    path(
        "<int:pk>/test/",
        views.source_test,
        name="test",
    ),

    path(
        "<int:pk>/sync/",
        views.source_sync,
        name="sync",
    ),

]