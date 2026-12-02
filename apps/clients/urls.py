from django.urls import path

from . import views

app_name = "clients"

urlpatterns = [

    path(
        "",
        views.client_list,
        name="list",
    ),

    path(
        "create/",
        views.client_create,
        name="create",
    ),

    path(
        "<int:pk>/",
        views.client_detail,
        name="detail",
    ),

    path(
        "<int:pk>/edit/",
        views.client_edit,
        name="edit",
    ),

    path(
        "<int:pk>/archive/",
        views.client_archive,
        name="archive",
    ),

    path(
        "<int:pk>/restore/",
        views.client_restore,
        name="restore",
    ),

    path(
        "<int:pk>/nap/edit/",
        views.nap_edit,
        name="nap_edit",
    ),

    path(
        "<int:pk>/nap/approve/",
        views.nap_approve,
        name="nap_approve",
    ),

    path(
        "<int:pk>/keywords/add/",
        views.keyword_form,
        name="keyword_add",
    ),

    path(
        "<int:pk>/keywords/<int:target_id>/edit/",
        views.keyword_form,
        name="keyword_edit",
    ),

    path(
        "<int:pk>/allocations/add/",
        views.allocation_form,
        name="allocation_add",
    ),

    path(
        "<int:pk>/allocations/<int:allocation_id>/edit/",
        views.allocation_form,
        name="allocation_edit",
    ),

    path(
        "<int:pk>/allocations/plan/",
        views.campaign_plan,
        name="campaign_plan",
    ),
]