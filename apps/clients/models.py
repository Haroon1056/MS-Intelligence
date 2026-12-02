from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models.functions import Lower

from .validators import (
    validate_web_url,
    validate_google_sheet_url,
)

class Client(models.Model):

    class Status(models.TextChoices):

        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        ARCHIVED = "archived", "Archived"

    class State(models.TextChoices):

        NSW = "NSW", "New South Wales"
        VIC = "VIC", "Victoria"
        QLD = "QLD", "Queensland"
        SA = "SA", "South Australia"
        WA = "WA", "Western Australia"
        TAS = "TAS", "Tasmania"
        NT = "NT", "Northern Territory"
        ACT = "ACT", "Australian Capital Territory"
        OTHER = "OTHER", "Other"

    name = models.CharField(
        max_length=200,
        unique=True,
    )

    website = models.URLField(
        max_length=500,
        validators=[validate_web_url],
    )

    industry = models.CharField(
        max_length=150,
        db_index=True,
    )

    country = models.CharField(
        max_length=100,
        default="Australia",
    )

    state = models.CharField(
        max_length=10,
        choices=State.choices,
        blank=True,
        db_index=True,
    )

    city = models.CharField(
        max_length=150,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    campaign_start = models.DateField(
        null=True,
        blank=True,
    )

    standard_monthly_allocation = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MaxValueValidator(100000)],
        help_text="Standard target before campaign adjustments.",
    )

    source_sheet_url = models.URLField(
        max_length=1000,
        blank=True,
        validators=[validate_google_sheet_url],
    )

    notes = models.TextField(
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_clients",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        ordering = ["name"]

        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="clients_name_ci_unique",
            )
        ]

    def __str__(self):
        return self.name

    @property
    def initials(self):

        words = self.name.split()

        return "".join(
            word[0].upper()
            for word in words[:2]
        )

    @property
    def location_display(self):

        return ", ".join(
            item
            for item in [
                self.city,
                self.state,
                self.country,
            ]
            if item
        )

class ClientNAP(models.Model):

    class AddressVisibility(models.TextChoices):

        PUBLIC = "public", "Public business address"

        SERVICE_AREA = (
            "service_area",
            "Service-area business — hide address",
        )

    client = models.OneToOneField(
        Client,
        on_delete=models.CASCADE,
        related_name="nap",
    )

    business_name = models.CharField(
        max_length=200,
        blank=True,
    )

    public_address = models.TextField(
        blank=True,
    )

    address_visibility = models.CharField(
        max_length=20,
        choices=AddressVisibility.choices,
        default=AddressVisibility.PUBLIC,
    )

    service_area = models.CharField(
        max_length=250,
        blank=True,
    )

    phone = models.CharField(
        max_length=50,
        blank=True,
    )

    website = models.URLField(
        max_length=500,
        blank=True,
        validators=[validate_web_url],
    )

    business_email = models.EmailField(
        blank=True,
    )

    approved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_client_naps",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):

        return f"NAP — {self.client.name}"

    @property
    def is_approved(self):

        return self.approved_at is not None

    @property
    def is_ready(self):

        required = all([
            self.business_name.strip(),
            self.phone.strip(),
            self.website.strip(),
        ])

        if not required:
            return False

        if self.address_visibility == self.AddressVisibility.PUBLIC:

            return bool(
                self.public_address.strip()
            )

        return bool(
            self.service_area.strip()
            and not self.public_address.strip()
        )

class TargetKeyword(models.Model):

    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="targets",
    )

    keyword = models.CharField(
        max_length=250,
    )

    target_url = models.URLField(
        max_length=1000,
        validators=[validate_web_url],
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        ordering = ["keyword", "target_url"]

        constraints = [
            models.UniqueConstraint(
                Lower("keyword"),
                models.F("target_url"),
                models.F("client"),
                name="clients_keyword_url_ci_unique",
            )
        ]

    def __str__(self):

        return self.keyword

class MonthlyAllocation(models.Model):

    class Source(models.TextChoices):

        MANUAL = "manual", "Manual allocation"

        CAMPAIGN = "campaign", "Campaign plan"

    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="allocations",
    )

    month = models.DateField(
        help_text="First day of the reporting month.",
    )

    target_links = models.PositiveIntegerField(
        validators=[MaxValueValidator(200000)],
    )

    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.MANUAL,
    )

    notes = models.CharField(
        max_length=500,
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_allocations",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:

        ordering = ["-month"]

        constraints = [

            models.UniqueConstraint(
                fields=["client", "month"],
                name="clients_unique_month_allocation",
            ),

            models.CheckConstraint(
                condition=models.Q(month__day=1),
                name="clients_allocation_month_first",
            ),
        ]

    def __str__(self):

        return (
            f"{self.client.name} — "
            f"{self.month:%B %Y}"
        )

class ClientEvent(models.Model):

    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="events",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    action = models.CharField(
        max_length=100,
    )

    description = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    class Meta:

        ordering = ["-created_at", "-pk"]

    def __str__(self):

        return (
            f"{self.client.name} — {self.action}"
        )