from django.urls import path
from . import views

app_name = "backlinks"

urlpatterns = [
    path(
        "",
        views.backlink_dashboard,
        name="index",
    ),
]