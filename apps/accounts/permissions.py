from django.core.exceptions import PermissionDenied

from .models import User

def can_manage_users(user):

    return bool(
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or user.role == User.Role.ADMIN
        )
    )

def manageable_users(actor):

    if not can_manage_users(actor):

        raise PermissionDenied(
            "You do not have permission to manage users."
        )

    queryset = User.objects.filter(
        is_superuser=False,
        is_staff=False,
    ).exclude(
        pk=actor.pk,
    )

    if not actor.is_superuser:

        queryset = queryset.exclude(
            role=User.Role.ADMIN
        )

    return queryset