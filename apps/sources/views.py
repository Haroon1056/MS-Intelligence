from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
)

from apps.clients.models import Client
from apps.clients.services import log_client_event
from apps.staff.models import StaffProfile

from .forms import SourceConfigForm
from .models import SourceConfig, SyncRun
from .permissions import source_admin_required
from .google_api import SourceError
from .selectors import get_source_state

from .services import (
    test_source_connection,
    sync_client,
)


@login_required
@source_admin_required
@never_cache
def source_list(request):

    search = request.GET.get(
        "q",
        "",
    ).strip()[:200]

    status = request.GET.get(
        "status",
        "",
    )

    clients = Client.objects.order_by(
        "name",
        "pk",
    )

    if search:

        clients = clients.filter(

            Q(name__icontains=search)

            | Q(industry__icontains=search)

        )

    rows = [
        get_source_state(client)
        for client in clients
    ]

    total_clients = len(rows)

    registered = sum(

        bool(row["client"].source_sheet_url)

        for row in rows

    )

    synchronised = sum(

        row["status"] == "Synchronised"

        for row in rows

    )

    failed = sum(

        row["status"] == "Refresh failed"

        for row in rows

    )

    statuses = [

        "No URL",

        "Not configured",

        "Ready to test",

        "Synchronised",

        "Refresh failed",

        "Running",

        "Disabled",

        "Archived",

        "Invalid URL",

    ]

    if status in statuses:

        rows = [
            row
            for row in rows
            if row["status"] == status
        ]

    page_obj = Paginator(
        rows,
        15,
    ).get_page(
        request.GET.get("page"),
    )

    return render(

        request,

        "sources/list.html",

        {

            "page_obj": page_obj,

            "total_clients": total_clients,

            "registered": registered,

            "synchronised": synchronised,

            "failed": failed,

            "statuses": statuses,

            "search": search,

            "selected_status": status,

        },
    )


@login_required
@source_admin_required
@never_cache
def source_detail(request, pk):

    client = get_object_or_404(
        Client,
        pk=pk,
    )

    state = get_source_state(client)

    snapshot = state["snapshot"]

    summary = snapshot.summary if snapshot else {}

    staff_summary = []

    staff_counts = summary.get("staff", {})

    staff_ids = [
        int(key)
        for key in staff_counts
        if str(key).isdigit()
    ]

    profiles = StaffProfile.objects.in_bulk(
        staff_ids,
    )

    for staff_id in staff_ids:

        profile = profiles.get(staff_id)

        staff_summary.append({

            "profile": profile,

            "name": (
                profile.display_name
                if profile
                else f"Staff ID {staff_id}"
            ),

            "records": staff_counts[str(staff_id)],

        })

    staff_summary.sort(
        key=lambda item: (
            -item["records"],
            item["name"],
        ),
    )

    monthly_summary = []

    allocations = {

        item.month.strftime("%Y-%m"): item.target_links

        for item in client.allocations.all()

    }

    for month, count in summary.get(
        "months",
        {},
    ).items():

        monthly_summary.append({

            "month": date.fromisoformat(
                month + "-01"
            ),

            "records": count,

            "target": allocations.get(month),

        })

    monthly_summary.sort(
        key=lambda item: item["month"],
        reverse=True,
    )

    return render(

        request,

        "sources/detail.html",

        {

            "client": client,

            "state": state,

            "snapshot": snapshot,

            "summary": summary,

            "staff_summary": staff_summary,

            "monthly_summary": monthly_summary,

            "history": client.sync_runs.select_related(
                "requested_by",
            )[:30],

        },

    )


@login_required
@source_admin_required
@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def source_configure(request, pk):

    client = get_object_or_404(

        Client.objects.select_for_update().exclude(
            status=Client.Status.ARCHIVED,
        ),

        pk=pk,

    )

    config = SourceConfig.objects.filter(
        client=client,
    ).first()

    if config is None:

        config = SourceConfig(
            client=client,
        )

    form = SourceConfigForm(

        request.POST
        if request.method == "POST"
        else None,

        instance=config,

    )

    if request.method == "POST" and form.is_valid():

        record = form.save(commit=False)

        record.client = client

        record.save()

        log_client_event(

            client,

            request.user,

            "Data source configured",

            "Google Sheets header and refresh settings saved.",

        )

        messages.success(
            request,
            "Source configuration saved.",
        )

        return redirect(
            "sources:detail",
            pk=client.pk,
        )

    return render(

        request,

        "sources/form.html",

        {

            "form": form,

            "client": client,

            "title": "Configure Data Source",

            "cancel_url": reverse(

                "sources:detail",

                args=[client.pk],

            ),

        },

    )


@login_required
@source_admin_required
@never_cache
@require_POST
def source_test(request, pk):

    client = get_object_or_404(
        Client,
        pk=pk,
    )

    try:

        tabs = test_source_connection(
            client,
        )

    except SourceError as exc:

        messages.error(
            request,
            str(exc),
        )

    except Exception:

        messages.error(
            request,
            "Unable to complete the connection test.",
        )

    else:

        messages.success(

            request,

            (
                f"Connection successful. "
                f"{len(tabs)} yearly Backlinks worksheet(s) "
                f"passed header validation."
            ),

        )

    return redirect(
        "sources:detail",
        pk=pk,
    )


@login_required
@source_admin_required
@never_cache
@require_POST
def source_sync(request, pk):

    client = get_object_or_404(
        Client,
        pk=pk,
    )

    try:

        run = sync_client(

            client.pk,

            actor=request.user,

        )

    except SourceError as exc:

        messages.error(
            request,
            str(exc),
        )

    else:

        if run.status == SyncRun.Status.SUCCESS:

            messages.success(

                request,

                (
                    "Synchronisation successful. "
                    f"{run.summary['records']} "
                    "backlink records recognised."
                ),

            )

        else:

            messages.error(

                request,

                run.error_message
                or "Synchronisation was not completed.",

            )

    return redirect(
        "sources:detail",
        pk=pk,
    )

@login_required
@source_admin_required
@require_POST
def attach_tracking_workbooks(request):
    from .workbooks import attach_workbooks
    try:
        attach_workbooks(request.user)
    except SourceError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Six tracking workbooks attached. Open a client source to browse its worksheets.")
    return redirect("sources:list")


@login_required
@source_admin_required
@never_cache
def worksheets(request, pk):
    from .google_api import GoogleSheetsReader
    from .services import configured_source
    from .workbooks import workbook_tabs, worksheet_preview
    client = get_object_or_404(Client, pk=pk)
    tabs, headers, rows, selected, error = [], [], [], None, ""
    try:
        config, sheet_id = configured_source(client)
        with GoogleSheetsReader(sheet_id, worksheet_names=config.selected_worksheets) as reader:
            tabs = workbook_tabs(reader)
            selected = next((t for t in tabs if str(t["id"]) == request.GET.get("tab")), None)
            if selected:
                headers, rows = worksheet_preview(reader, selected)
    except SourceError as exc:
        error = str(exc)
    return render(request, "sources/worksheets.html", {
        "client": client, "tabs": tabs, "selected": selected, "headers": headers,
        "rows": rows, "error": error,
    })
