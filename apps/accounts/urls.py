from django.urls import path

from django.contrib.auth.views import LogoutView

from . import views

app_name = "accounts"

urlpatterns = [

    path(
        "login/",
        views.WorkLoginView.as_view(),
        name="login",
    ),

    path(
        "logout/",
        LogoutView.as_view(),
        name="logout",
    ),

    path(
        "profile/",
        views.profile,
        name="profile",
    ),

    path(
        "password/change/",
        views.WorkPasswordChangeView.as_view(),
        name="password_change",
    ),

    path(
        "users/",
        views.user_list,
        name="users",
    ),

    path(
        "users/create/",
        views.user_create,
        name="user_create",
    ),

    path(
        "users/<int:pk>/edit/",
        views.user_edit,
        name="user_edit",
    ),

]