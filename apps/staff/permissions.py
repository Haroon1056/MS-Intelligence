from functools import wraps

from django.core.exceptions import PermissionDenied


def can_manage_staff(user):

    return bool(
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or user.role == "admin"
        )
    )


def can_view_staff(user):

    return bool(
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or user.role in (
                "admin",
                "management",
                "auditor",
            )
        )
    )


def is_backlinker(user):

    return bool(
        user.is_authenticated
        and user.is_active
        and user.role == "backlinker"
        and not user.is_staff
        and not user.is_superuser
    )


def staff_view_required(view_func):

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):

        if not can_view_staff(request.user):

            raise PermissionDenied(
                "You cannot access the staff directory."
            )

        return view_func(request, *args, **kwargs)

    return wrapped


def staff_manage_required(view_func):

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):

        if not can_manage_staff(request.user):

            raise PermissionDenied(
                "You cannot modify staff information."
            )

        return view_func(request, *args, **kwargs)

    return wrapped