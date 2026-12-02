from django.conf import settings
from django.core.validators import (
    MinValueValidator,
    MaxValueValidator,
)
from django.db import models


class SourceConfig(models.Model):
    @property
    def selected_worksheets(self):
        return tuple(
            line.strip()
            for line in self.worksheet_names.splitlines()
            if line.strip()
        )

    client = models.OneToOneField(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="source_config",
    )

    enabled = models.BooleanField(
        default=True,
        db_index=True,
    )

    header_row = models.PositiveIntegerField(
        default=1,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(100),
        ],
        help_text="Row containing the actual column headings.",
    )

    header_overrides = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Optional header row overrides by worksheet name."
        ),
    )

    worksheet_names = models.TextField(
        blank=True,
        default="",
        help_text=(
            "Optional: enter one exact worksheet name per line. "
            "Leave empty for automatic Backlinks detection."
        ),
    )
    

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return self.client.name


class SyncRun(models.Model):

    class Status(models.TextChoices):

        RUNNING = "running", "Running"
        SUCCESS = "success", "Successful"
        FAILED = "failed", "Failed"

    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="sync_runs",
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sheet_sync_runs",
    )

    source_signature = models.CharField(
        max_length=64,
        db_index=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RUNNING,
        db_index=True,
    )

    started_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    finished_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    summary = models.JSONField(
        default=dict,
        blank=True,
    )

    error_message = models.CharField(
        max_length=500,
        blank=True,
    )

    class Meta:

        ordering = ["-started_at", "-pk"]

        constraints = [

            models.UniqueConstraint(
                fields=["client"],
                condition=models.Q(status="running"),
                name="sources_one_running_sync_per_client",
            ),

        ]

        indexes = [

            models.Index(
                fields=[
                    "client",
                    "source_signature",
                    "status",
                    "-started_at",
                ],
                name="sources_snapshot_lookup_idx",
            ),

        ]

    def __str__(self):

        return (
            f"{self.client.name} — "
            f"{self.get_status_display()}"
        )