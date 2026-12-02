from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import (
    Client,
    ClientEvent,
    MonthlyAllocation,
)

def log_client_event(
    client,
    actor,
    action,
    description="",
):

    return ClientEvent.objects.create(
        client=client,
        actor=actor,
        action=action,
        description=description,
    )

def add_months(value, months):

    index = (
        value.year * 12
        + value.month
        - 1
        + months
    )

    year, month = divmod(index, 12)

    return date(
        year,
        month + 1,
        1,
    )

def calculate_campaign_plan(
    start_month,
    standard_links,
):

    if (
        not isinstance(standard_links, int)
        or standard_links < 1
        or standard_links > 100000
    ):

        raise ValidationError(
            "Invalid standard monthly allocation."
        )

    if start_month.day != 1:

        raise ValidationError(
            "Campaign must begin with a reporting month."
        )

    second_month = standard_links // 2

    third_month = standard_links - second_month

    amounts = [
        standard_links * 2,
        second_month,
        third_month,
        standard_links,
    ]

    return [
        {
            "month": add_months(start_month, index),
            "target_links": amount,
        }
        for index, amount in enumerate(amounts)
    ]

@transaction.atomic
def create_campaign_plan(
    client,
    actor,
    start_month,
    standard_links,
):

    client = Client.objects.select_for_update().get(
        pk=client.pk,
    )

    if client.status == Client.Status.ARCHIVED:

        raise ValidationError(
            "Restore the client before creating a campaign plan."
        )

    plan = calculate_campaign_plan(
        start_month,
        standard_links,
    )

    months = [
        item["month"]
        for item in plan
    ]

    existing = MonthlyAllocation.objects.filter(
        client=client,
        month__in=months,
    )

    if existing.exists():

        raise ValidationError(
            (
                "One or more selected months already have "
                "allocations. No existing targets were changed."
            )
        )

    for item in plan:

        MonthlyAllocation.objects.create(
            client=client,
            month=item["month"],
            target_links=item["target_links"],
            source=MonthlyAllocation.Source.CAMPAIGN,
            notes="Initial four-month campaign plan.",
            created_by=actor,
        )

    log_client_event(
        client,
        actor,
        "Campaign plan created",
        (
            f"Four monthly allocations created from "
            f"{start_month:%B %Y}. "
            f"Standard allocation used: {standard_links}."
        ),
    )

    return plan