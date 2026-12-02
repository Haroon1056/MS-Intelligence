from django.urls import path

from . import views, operations

app_name = "core"

urlpatterns = [
    path("intelligence/", operations.intelligence, name="intelligence"),
    path("intelligence/export/", operations.export_report, name="export_report"),
    path("daily-reports/", operations.daily_reports, name="daily_reports"),
    path("daily-reports/<int:pk>/review/", operations.review_report, name="review_report"),
    path("audits/", operations.audits, name="audits"),
    path("citations/", operations.citations, name="citations"),
    path("citations/upload/", operations.upload_citations, name="upload_citations"),

    path(
        "",
        views.dashboard,
        name="home",
    ),

    path(
        "dashboard/",
        views.dashboard,
        name="dashboard",
    ),

    path(
        "health/",
        views.health,
        name="health",
    ),

]