from functools import wraps

from django.core.exceptions import PermissionDenied

from apps.accounts.models import User

def can_manage_clients(user):

    return bool(
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or user.role == User.Role.ADMIN
        )
    )

def can_view_clients(user):

    return bool(
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or user.role in (
                User.Role.ADMIN,
                User.Role.MANAGEMENT,
                User.Role.AUDITOR,
            )
        )
    )

def client_view_required(view_func):

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):

        if not can_view_clients(request.user):

            raise PermissionDenied(
                "You cannot access client management."
            )

        return view_func(request, *args, **kwargs)

    return wrapped

def client_manage_required(view_func):

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):

        if not can_manage_clients(request.user):

            raise PermissionDenied(
                "You cannot modify client information."
            )

        return view_func(request, *args, **kwargs)

    return wrapped