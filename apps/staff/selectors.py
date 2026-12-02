from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.clients.models import Client

from .models import (
    StaffProfile,
    ClientAssignment,
)

from .permissions import is_backlinker


def current_assignments(queryset=None, on_date=None):

    if queryset is None:

        queryset = ClientAssignment.objects.all()

    today = on_date or timezone.localdate()

    return queryset.filter(

        enabled=True,

        starts_on__lte=today,

        staff__status__in=[
            StaffProfile.Status.ACTIVE,
            StaffProfile.Status.TRAINING,
        ],

        staff__user__is_active=True,

        staff__user__role="backlinker",

        staff__user__is_staff=False,

        staff__user__is_superuser=False,

        client__status__in=[
            Client.Status.ACTIVE,
            Client.Status.PAUSED,
        ],

    ).filter(

        Q(ends_on__isnull=True)
        | Q(ends_on__gte=today)

    )


def assigned_clients_for(user, on_date=None):

    if not is_backlinker(user):

        return Client.objects.none()

    assignments = current_assignments(

        ClientAssignment.objects.filter(

            staff__user_id=user.pk,

            client_id=OuterRef("pk"),

        ),

        on_date=on_date,
    )

    return Client.objects.filter(

        Exists(assignments)

    ).defer(

        "source_sheet_url",

        "notes",

    ).order_by("name")


def visible_clients_for(user):

    from apps.clients.permissions import can_view_clients

    if can_view_clients(user):

        return Client.objects.all()

    return assigned_clients_for(user)