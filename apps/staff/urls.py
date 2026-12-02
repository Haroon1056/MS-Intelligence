from django.urls import path

from . import views


app_name = "staff"


urlpatterns = [

    path(
        "",
        views.staff_list,
        name="list",
    ),

    path(
        "create/",
        views.staff_create,
        name="create",
    ),

    path(
        "my-clients/",
        views.my_clients,
        name="my_clients",
    ),

    path(
        "<int:pk>/",
        views.staff_detail,
        name="detail",
    ),

    path(
        "<int:pk>/edit/",
        views.staff_edit,
        name="edit",
    ),

    path(
        "<int:pk>/aliases/add/",
        views.alias_add,
        name="alias_add",
    ),

    path(
        "<int:pk>/aliases/<int:alias_id>/toggle/",
        views.alias_toggle,
        name="alias_toggle",
    ),

    path(
        "<int:pk>/assignments/add/",
        views.assignment_form,
        name="assignment_add",
    ),

    path(
        "<int:pk>/assignments/<int:assignment_id>/edit/",
        views.assignment_form,
        name="assignment_edit",
    ),

]