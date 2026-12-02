from functools import wraps

from django.core.exceptions import PermissionDenied


def can_manage_sources(user):

    return bool(
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or user.role == "admin"
        )
    )


def source_admin_required(view_func):

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):

        if not can_manage_sources(request.user):

            raise PermissionDenied(
                "You cannot manage Google Sheets connections."
            )

        return view_func(request, *args, **kwargs)

    return wrapped