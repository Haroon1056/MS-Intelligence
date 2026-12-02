import unicodedata

from django.conf import settings
from django.db import models
from django.utils import timezone


def normalize_staff_name(value):

    value = unicodedata.normalize(
        "NFKC",
        value or "",
    )

    return " ".join(value.split()).casefold()


class StaffProfile(models.Model):

    class Status(models.TextChoices):

        ACTIVE = "active", "Active"

        TRAINING = "training", "In Training"

        INACTIVE = "inactive", "Inactive"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="staff_profile",
    )

    display_name = models.CharField(
        max_length=200,
    )

    job_title = models.CharField(
        max_length=150,
        default="SEO Backlink Specialist",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    joined_on = models.DateField(
        blank=True,
        null=True,
    )

    notes = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        ordering = ["display_name", "pk"]

    def __str__(self):

        return self.display_name

    @property
    def initials(self):

        return "".join(
            word[0].upper()
            for word in self.display_name.split()[:2]
        )

    @property
    def is_operational(self):

        return (
            self.user.is_active
            and self.user.role == "backlinker"
            and not self.user.is_staff
            and not self.user.is_superuser
            and self.status in (
                self.Status.ACTIVE,
                self.Status.TRAINING,
            )
        )


class StaffAlias(models.Model):

    staff = models.ForeignKey(
        StaffProfile,
        on_delete=models.PROTECT,
        related_name="aliases",
    )

    label = models.CharField(
        max_length=200,
    )

    normalized_name = models.CharField(
        max_length=512,
        unique=True,
        editable=False,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:

        ordering = ["label"]

    def save(self, *args, **kwargs):

        self.label = " ".join(self.label.split())

        self.normalized_name = normalize_staff_name(
            self.label,
        )

        if kwargs.get("update_fields") is not None:

            if "label" in kwargs["update_fields"]:

                kwargs["update_fields"] = set(
                    kwargs["update_fields"]
                ) | {"normalized_name"}

        super().save(*args, **kwargs)

    def __str__(self):

        return self.label


class ClientAssignment(models.Model):

    staff = models.ForeignKey(
        StaffProfile,
        on_delete=models.PROTECT,
        related_name="assignments",
    )

    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="staff_assignments",
    )

    starts_on = models.DateField()

    ends_on = models.DateField(
        blank=True,
        null=True,
    )

    enabled = models.BooleanField(
        default=True,
        db_index=True,
    )

    notes = models.TextField(
        blank=True,
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_staff_assignments",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        ordering = ["-starts_on", "-pk"]

        constraints = [

            models.UniqueConstraint(
                fields=[
                    "staff",
                    "client",
                    "starts_on",
                ],
                name="staff_assignment_unique_start",
            ),

            models.CheckConstraint(
                condition=(
                    models.Q(ends_on__isnull=True)
                    | models.Q(
                        ends_on__gte=models.F("starts_on")
                    )
                ),
                name="staff_assignment_valid_period",
            ),
        ]

        indexes = [
            models.Index(
                fields=[
                    "staff",
                    "enabled",
                    "starts_on",
                ],
            ),
        ]

    def __str__(self):

        return (
            f"{self.staff.display_name} — "
            f"{self.client.name}"
        )

    @property
    def access_status(self):

        today = timezone.localdate()

        if not self.enabled:

            return "Revoked"

        if self.ends_on and self.ends_on < today:

            return "Expired"

        if self.starts_on > today:

            return "Scheduled"

        if not self.staff.is_operational:

            return "Staff inactive"

        if self.client.status == "archived":

            return "Client archived"

        return "Current"


class StaffEvent(models.Model):

    staff = models.ForeignKey(
        StaffProfile,
        on_delete=models.PROTECT,
        related_name="events",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )

    action = models.CharField(
        max_length=100,
    )

    description = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:

        ordering = ["-created_at", "-pk"]

    def __str__(self):

        return (
            f"{self.staff.display_name} — {self.action}"
        )