from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
)

from apps.clients.models import Client, ClientNAP

from .models import (
    StaffProfile,
    StaffAlias,
    ClientAssignment,
)

from .forms import (
    StaffProfileForm,
    StaffAliasForm,
    ClientAssignmentForm,
)

from .permissions import (
    can_manage_staff,
    is_backlinker,
    staff_view_required,
    staff_manage_required,
)

from .selectors import (
    current_assignments,
    assigned_clients_for,
)

from .services import (
    log_staff_event,
    record_assignment_event,
)


def render_staff_form(
    request,
    form,
    title,
    description,
    cancel_url,
):

    return render(

        request,

        "staff/form.html",

        {

            "form": form,

            "title": title,

            "description": description,

            "cancel_url": cancel_url,

        },
    )


# =============================================
# STAFF DIRECTORY
# =============================================


@login_required
@staff_view_required
def staff_list(request):

    search = request.GET.get("q", "").strip()[:200]

    status = request.GET.get("status", "")

    queryset = StaffProfile.objects.select_related(
        "user",
    )

    if search:

        queryset = queryset.filter(

            Q(display_name__icontains=search)

            | Q(user__email__icontains=search)

            | Q(job_title__icontains=search)

            | Q(aliases__label__icontains=search)

        ).distinct()

    if status in StaffProfile.Status.values:

        queryset = queryset.filter(
            status=status,
        )

    queryset = queryset.order_by(
        "display_name",
        "pk",
    )

    total_staff = queryset.count()

    operational = queryset.filter(

        status__in=[
            StaffProfile.Status.ACTIVE,
            StaffProfile.Status.TRAINING,
        ],

        user__is_active=True,

        user__role="backlinker",

        user__is_staff=False,

        user__is_superuser=False,

    ).count()

    training = queryset.filter(

        status=StaffProfile.Status.TRAINING,

    ).count()

    assignments = current_assignments(

        ClientAssignment.objects.filter(

            staff_id__in=queryset.values("pk"),

        ),

    )

    page_obj = Paginator(
        queryset,
        15,
    ).get_page(
        request.GET.get("page"),
    )

    staff_ids = [
        profile.pk for profile in page_obj
    ]

    counts = dict(

        assignments.filter(
            staff_id__in=staff_ids,
        ).values(
            "staff_id",
        ).annotate(
            total=Count("client_id", distinct=True),
        ).values_list(
            "staff_id",
            "total",
        )

    )

    for profile in page_obj:

        profile.current_client_count = counts.get(
            profile.pk,
            0,
        )

    from apps.backlinks.selectors import load_analytics_sources, aggregate_analytics
    from apps.clients.models import Client
    sources, coverage = load_analytics_sources(list(Client.objects.exclude(status=Client.Status.ARCHIVED)))
    stats = aggregate_analytics(sources, month=timezone.localdate().strftime('%Y-%m'))
    for profile in page_obj:
        profile.recorded_links = stats['staff'].get(str(profile.pk), 0) if sources else None

    return render(

        request,

        "staff/list.html",

        {

            "page_obj": page_obj,

            "total_staff": total_staff,

            "operational": operational,
            "snapshot_coverage": len(sources),
            "snapshot_total": len(coverage),

            "training": training,

            "current_assignment_count": assignments.count(),

            "statuses": StaffProfile.Status.choices,

            "search": search,

            "selected_status": status,

            "can_manage": can_manage_staff(request.user),

        },
    )


# =============================================
# STAFF PROFILE
# =============================================


@login_required
@staff_view_required
def staff_detail(request, pk):

    profile = get_object_or_404(

        StaffProfile.objects.select_related("user"),

        pk=pk,

    )

    assignments = profile.assignments.select_related(

        "client",

        "staff",

        "staff__user",

    )

    return render(

        request,

        "staff/detail.html",

        {

            "profile": profile,

            "assignments": assignments,

            "current_count": current_assignments(
                assignments,
            ).count(),

            "aliases": profile.aliases.all(),

            "events": profile.events.select_related(
                "actor",
            )[:30],

            "can_manage": can_manage_staff(
                request.user,
            ),

        },
    )


# =============================================
# CREATE STAFF PROFILE
# =============================================


@login_required
@staff_manage_required
@require_http_methods(["GET", "POST"])
def staff_create(request):

    form = StaffProfileForm(

        request.POST if request.method == "POST" else None,

    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                profile = form.save()

                log_staff_event(

                    profile,

                    request.user,

                    "Staff profile created",

                    "Linked to an existing user account.",

                )

        except IntegrityError:

            form.add_error(
                "user",
                "This account already has a staff profile.",
            )

        else:

            messages.success(
                request,
                "Staff profile created successfully.",
            )

            return redirect(

                "staff:detail",

                pk=profile.pk,

            )

    return render_staff_form(

        request,

        form,

        "Add Backlinker",

        "Create a staff profile using an existing backlinker account.",

        reverse("staff:list"),

    )


# =============================================
# EDIT STAFF PROFILE
# =============================================


@login_required
@staff_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def staff_edit(request, pk):

    profile = get_object_or_404(

        StaffProfile.objects.select_for_update(),

        pk=pk,

    )

    form = StaffProfileForm(

        request.POST if request.method == "POST" else None,

        instance=profile,

    )

    if request.method == "POST" and form.is_valid():

        form.save()

        if form.has_changed():

            log_staff_event(

                profile,

                request.user,

                "Staff profile updated",

                "Updated fields: " + ", ".join(form.changed_data),

            )

        messages.success(
            request,
            "Staff profile updated.",
        )

        return redirect(
            "staff:detail",
            pk=pk,
        )

    return render_staff_form(

        request,

        form,

        "Edit Staff Profile",

        profile.display_name,

        reverse("staff:detail", args=[pk]),

    )


# =============================================
# STAFF ALIASES
# =============================================


@login_required
@staff_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def alias_add(request, pk):

    profile = get_object_or_404(

        StaffProfile.objects.select_for_update(),

        pk=pk,

    )

    form = StaffAliasForm(

        request.POST if request.method == "POST" else None,

    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                alias = form.save(commit=False)

                alias.staff = profile

                alias.save()

                log_staff_event(

                    profile,

                    request.user,

                    "Staff alias registered",

                    alias.label,

                )

        except IntegrityError:

            form.add_error(
                "label",
                "This alias is already registered.",
            )

        else:

            messages.success(
                request,
                "Staff alias added.",
            )

            return redirect(
                "staff:detail",
                pk=pk,
            )

    return render_staff_form(

        request,

        form,

        "Register Staff Alias",

        (
            "Register the exact name used in a spreadsheet. "
            "Aliases must identify one staff member only."
        ),

        reverse("staff:detail", args=[pk]),

    )


@login_required
@staff_manage_required
@require_POST
@transaction.atomic
def alias_toggle(request, pk, alias_id):

    profile = get_object_or_404(

        StaffProfile.objects.select_for_update(),

        pk=pk,

    )

    alias = get_object_or_404(

        StaffAlias,

        staff=profile,

        pk=alias_id,

    )

    alias.is_active = not alias.is_active

    alias.save(
        update_fields=["is_active"],
    )

    log_staff_event(

        profile,

        request.user,

        "Staff alias status changed",

        f"{alias.label}: active={alias.is_active}",

    )

    messages.success(
        request,
        "Alias status updated.",
    )

    return redirect(
        "staff:detail",
        pk=pk,
    )


# =============================================
# CLIENT ASSIGNMENTS
# =============================================


@login_required
@staff_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def assignment_form(request, pk, assignment_id=None):

    profile = get_object_or_404(

        StaffProfile.objects.select_for_update(),

        pk=pk,

    )

    if assignment_id is None:

        assignment = ClientAssignment(
            staff=profile,
        )

        title = "Assign Client"

    else:

        assignment = get_object_or_404(

            ClientAssignment,

            staff=profile,

            pk=assignment_id,

        )

        title = "Edit Client Assignment"

    form = ClientAssignmentForm(

        request.POST if request.method == "POST" else None,

        instance=assignment,

        staff=profile,

        initial={
            "starts_on": timezone.localdate(),
        } if assignment_id is None else None,

    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                record = form.save(commit=False)

                record.staff = profile

                client = Client.objects.select_for_update().get(

                    pk=record.client_id,

                )

                if (

                    client.status == Client.Status.ARCHIVED

                    and record.enabled

                ):

                    form.add_error(
                        "enabled",
                        "The client has been archived.",
                    )

                elif (

                    record.enabled

                    and not profile.is_operational

                ):

                    form.add_error(
                        "enabled",
                        "The staff account is not operational.",
                    )

                else:

                    if assignment_id is None:

                        record.assigned_by = request.user

                    record.save()

                    record_assignment_event(

                        record,

                        request.user,

                        (
                            "Client assigned"
                            if assignment_id is None
                            else "Client assignment updated"
                        ),

                    )

        except IntegrityError:

            form.add_error(

                None,

                "The assignment conflicts with an existing record.",

            )

        else:

            if not form.errors:

                messages.success(
                    request,
                    "Client assignment saved.",
                )

                return redirect(
                    "staff:detail",
                    pk=pk,
                )

    return render_staff_form(

        request,

        form,

        title,

        profile.display_name,

        reverse("staff:detail", args=[pk]),

    )


# =============================================
# BACKLINKER WORKSPACE
# =============================================


@login_required
def my_clients(request):

    if not is_backlinker(request.user):

        raise PermissionDenied(
            "This page is reserved for backlinkers."
        )

    profile = StaffProfile.objects.filter(

        user=request.user,

    ).first()

    clients = assigned_clients_for(request.user)

    return render(

        request,

        "staff/my_clients.html",

        {

            "profile": profile,

            "clients": clients,

            "client_count": clients.count(),

        },
    )


def assigned_client_detail(request, pk, month):

    """
    Restricted client detail.

    Called by the existing client detail view
    after identifying a backlinker request.
    """

    client = get_object_or_404(

        assigned_clients_for(request.user),

        pk=pk,

    )

    nap = ClientNAP.objects.filter(

        client=client,

        approved_at__isnull=False,

    ).first()

    if nap is not None and not nap.is_ready:

        nap = None

    allocation = client.allocations.filter(

        month=month,

    ).first()

    return render(

        request,

        "staff/assigned_client.html",

        {

            "client": client,

            "nap": nap,

            "targets": client.targets.filter(

                is_active=True,

            ),

            "allocation": allocation,

            "month_value": month.strftime("%Y-%m"),

            "selected_month": month,

        },
    )