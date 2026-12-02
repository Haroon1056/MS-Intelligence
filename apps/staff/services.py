from django.core.exceptions import ValidationError
from django.db.models import Q

from apps.clients.services import log_client_event

from .models import (
    StaffProfile,
    StaffAlias,
    ClientAssignment,
    StaffEvent,
    normalize_staff_name,
)


def log_staff_event(
    staff,
    actor,
    action,
    description="",
):

    return StaffEvent.objects.create(

        staff=staff,

        actor=actor,

        action=action,

        description=description,

    )


def resolve_staff_identity(value):

    """
    Resolve an explicitly registered spreadsheet staff name.

    Unknown names return None.
    Inactive staff can still be identified historically.
    This function does not grant access to client data.
    """

    key = normalize_staff_name(value)

    if not key:

        return None

    if "@" in key:

        return StaffProfile.objects.select_related(
            "user"
        ).filter(

            user__email__iexact=key

        ).first()

    alias = StaffAlias.objects.select_related(

        "staff",

        "staff__user",

    ).filter(

        normalized_name=key,

        is_active=True,

    ).first()

    if alias is None:

        return None

    return alias.staff


def validate_assignment_overlap(
    staff,
    client,
    starts_on,
    ends_on=None,
    assignment_id=None,
    enabled=True,
):

    if not enabled:

        return

    queryset = ClientAssignment.objects.filter(

        staff=staff,

        client=client,

        enabled=True,

    )

    if assignment_id is not None:

        queryset = queryset.exclude(
            pk=assignment_id,
        )

    queryset = queryset.filter(

        Q(ends_on__isnull=True)
        | Q(ends_on__gte=starts_on)

    )

    if ends_on:

        queryset = queryset.filter(
            starts_on__lte=ends_on,
        )

    if queryset.exists():

        raise ValidationError(

            "This staff member already has an overlapping "
            "assignment for the selected client."

        )


def record_assignment_event(
    assignment,
    actor,
    action,
):

    description = (

        f"{assignment.staff.display_name} — "
        f"{assignment.client.name}. "
        f"Start: {assignment.starts_on}. "
        f"End: {assignment.ends_on or 'Open-ended'}. "
        f"Enabled: {assignment.enabled}."

    )

    log_staff_event(

        assignment.staff,

        actor,

        action,

        description,

    )

    log_client_event(

        assignment.client,

        actor,

        action,

        description,

    )