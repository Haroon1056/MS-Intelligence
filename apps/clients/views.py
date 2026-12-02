from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import (
    Count,
    OuterRef,
    Q,
    Subquery,
    Sum,
)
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

from .forms import (
    ClientForm,
    ClientNAPForm,
    TargetKeywordForm,
    MonthlyAllocationForm,
    CampaignPlanForm,
)
from .models import (
    Client,
    ClientNAP,
    TargetKeyword,
    MonthlyAllocation,
)
from .permissions import (
    can_manage_clients,
    client_view_required,
    client_manage_required,
)
from .services import (
    log_client_event,
    create_campaign_plan,
)

from django.core.exceptions import PermissionDenied

from apps.staff.permissions import is_backlinker

from apps.staff.selectors import current_assignments

from apps.staff.views import assigned_client_detail

from .permissions import can_view_clients

from apps.sources.selectors import get_source_state

def selected_month(request):

    value = request.GET.get("month", "")

    try:

        month = datetime.strptime(
            value,
            "%Y-%m",
        ).date()

        if not 2000 <= month.year <= 2100:
            raise ValueError

        return month.replace(day=1)

    except ValueError:

        return timezone.localdate().replace(day=1)

def detail_url(client, tab="overview"):

    url = reverse(
        "clients:detail",
        args=[client.pk],
    )

    return f"{url}?tab={tab}"

def editable_client(pk):

    return get_object_or_404(
        Client.objects.select_for_update().exclude(
            status=Client.Status.ARCHIVED,
        ),
        pk=pk,
    )

def render_form(
    request,
    form,
    title,
    description,
    cancel_url,
):

    return render(
        request,
        "clients/form.html",
        {
            "form": form,
            "title": title,
            "description": description,
            "cancel_url": cancel_url,
        },
    )

# =====================================================
# CLIENT LIST AND FILTERS
# =====================================================

@login_required
def client_list(request):

    if not can_view_clients(request.user):

        if is_backlinker(request.user):

            return redirect("staff:my_clients")

        raise PermissionDenied(
            "You cannot access client management."
        )

    search = request.GET.get("q", "").strip()[:200]
    industry = request.GET.get("industry", "").strip()
    state = request.GET.get("state", "").strip()
    status = request.GET.get("status", "").strip()
    sort = request.GET.get("sort", "name")

    month = selected_month(request)

    monthly_allocation = MonthlyAllocation.objects.filter(
        client=OuterRef("pk"),
        month=month,
    ).values("target_links")[:1]

    queryset = Client.objects.annotate(

        monthly_target=Subquery(
            monthly_allocation,
        ),

        active_keywords=Count(
            "targets",
            filter=Q(targets__is_active=True),
            distinct=True,
        ),
    )

    if search:

        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(website__icontains=search)
            | Q(industry__icontains=search)
            | Q(city__icontains=search)
        )

    if industry:
        queryset = queryset.filter(
            industry=industry,
        )

    if state in Client.State.values:
        queryset = queryset.filter(
            state=state,
        )

    if status in Client.Status.values:
        queryset = queryset.filter(
            status=status,
        )

    sort_options = {

        "name": ("name", "pk"),

        "newest": ("-created_at", "-pk"),

        "updated": ("-updated_at", "-pk"),

        "allocation": (
            "-monthly_target",
            "name",
            "pk",
        ),
    }

    queryset = queryset.order_by(
        *sort_options.get(
            sort,
            sort_options["name"],
        )
    )

    total_clients = queryset.count()

    active_clients = queryset.filter(
        status=Client.Status.ACTIVE,
    ).count()

    paused_clients = queryset.filter(
        status=Client.Status.PAUSED,
    ).count()

    archived_clients = queryset.filter(
        status=Client.Status.ARCHIVED,
    ).count()

    totals = queryset.aggregate(

        total_allocation=Sum(
            "monthly_target",
        ),

        allocated_clients=Count(
            "monthly_target",
        ),
    )

    paginator = Paginator(
        queryset,
        15,
    )

    page_obj = paginator.get_page(
        request.GET.get("page"),
    )

    industries = (
        Client.objects
        .exclude(industry="")
        .order_by("industry")
        .values_list("industry", flat=True)
        .distinct()
    )

    from apps.backlinks.selectors import load_analytics_sources, aggregate_analytics
    sources, coverage = load_analytics_sources(list(queryset.exclude(status=Client.Status.ARCHIVED)))
    by_client = {source['client_id']: source for source in sources}
    output_total = 0
    for source in sources:
        output_total += aggregate_analytics([source], month=month.strftime('%Y-%m'))['unique_published']
    for client in page_obj:
        source = by_client.get(client.pk)
        client.recorded_links = aggregate_analytics([source], month=month.strftime('%Y-%m'))['unique_published'] if source else None

    context = {

        "page_obj": page_obj,
        "recorded_total": output_total if sources else None,
        "analytics_coverage": len(sources),

        "total_clients": total_clients,

        "active_clients": active_clients,

        "paused_clients": paused_clients,

        "archived_clients": archived_clients,

        "total_allocation": totals["total_allocation"],

        "allocated_clients": totals["allocated_clients"],

        "industries": industries,

        "states": Client.State.choices,

        "statuses": Client.Status.choices,

        "selected_month": month,

        "month_value": month.strftime("%Y-%m"),

        "can_manage": can_manage_clients(
            request.user,
        ),

        "filters": {

            "q": search,

            "industry": industry,

            "state": state,

            "status": status,

            "sort": sort,
        },
    }

    return render(
        request,
        "clients/list.html",
        context,
    )

# =====================================================
# CLIENT DETAIL
# =====================================================

@login_required
def client_detail(request, pk):

    month = selected_month(request)

    if not can_view_clients(request.user):

        if is_backlinker(request.user):

            return assigned_client_detail(
                request,
                pk,
                month,
            )

        raise PermissionDenied(
            "You cannot access this client."
        )

    client = get_object_or_404(
        Client,
        pk=pk,
    )

    can_admin = can_manage_clients(
        request.user,
    )

    allowed_tabs = [
        "overview",
        "keywords",
        "allocations",
        "nap",
        "activity",
    ]

    if can_admin:
        allowed_tabs.append("source")

    tab = request.GET.get("tab", "overview")

    if tab not in allowed_tabs:
        tab = "overview"

    allocation = client.allocations.filter(
        month=month,
    ).first()

    context = {

        "client": client,

        "tab": tab,

        "assigned_staff": current_assignments(

            client.staff_assignments.all(),

        ).select_related(

            "staff",

            "staff__user",

        ),

        "source_state": (
            get_source_state(client)
            if can_admin and tab == "source"
            else None
        ),

        "selected_month": month,

        "month_value": month.strftime("%Y-%m"),

        "current_allocation": allocation,

        "targets": client.targets.all(),

        "active_keywords": client.targets.filter(
            is_active=True,
        ).count(),

        "allocations": client.allocations.all(),

        "nap": getattr(client, "nap", None),

        "events": client.events.select_related(
            "actor",
        )[:30],

        "can_admin": can_admin,

        "can_manage": (
            can_admin
            and client.status != Client.Status.ARCHIVED
        ),
    }

    return render(
        request,
        "clients/detail.html",
        context,
    )

# =====================================================
# CREATE CLIENT
# =====================================================

@login_required
@client_manage_required
@require_http_methods(["GET", "POST"])
def client_create(request):

    form = ClientForm(
        request.POST if request.method == "POST" else None,
    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                client = form.save(commit=False)

                client.created_by = request.user

                client.save()

                log_client_event(
                    client,
                    request.user,
                    "Client created",
                    "New client profile registered.",
                )

        except IntegrityError:

            form.add_error(
                "name",
                "Unable to create client. Check for duplicates.",
            )

        else:

            messages.success(
                request,
                "Client created successfully.",
            )

            return redirect(
                "clients:detail",
                pk=client.pk,
            )

    return render_form(
        request,
        form,
        "Add Client",
        "Register a business and configure its campaign information.",
        reverse("clients:list"),
    )

# =====================================================
# EDIT CLIENT
# =====================================================

@login_required
@client_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def client_edit(request, pk):

    client = editable_client(pk)

    form = ClientForm(

        request.POST if request.method == "POST" else None,

        instance=client,
    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                form.save()

                if form.has_changed():

                    log_client_event(
                        client,
                        request.user,
                        "Client updated",
                        (
                            "Updated fields: "
                            + ", ".join(form.changed_data)
                        ),
                    )

        except IntegrityError:

            form.add_error(
                "name",
                "Unable to save client. Check for duplicates.",
            )

        else:

            messages.success(
                request,
                "Client information updated.",
            )

            return redirect(
                "clients:detail",
                pk=client.pk,
            )

    return render_form(
        request,
        form,
        "Edit Client",
        client.name,
        detail_url(client),
    )

# =====================================================
# ARCHIVE AND RESTORE
# =====================================================

@login_required
@client_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def client_archive(request, pk):

    client = get_object_or_404(
        Client.objects.select_for_update(),
        pk=pk,
    )

    if client.status == Client.Status.ARCHIVED:

        return redirect(
            "clients:detail",
            pk=pk,
        )

    if request.method == "POST":

        client.status = Client.Status.ARCHIVED

        client.save(
            update_fields=["status", "updated_at"],
        )

        log_client_event(
            client,
            request.user,
            "Client archived",
            "Client history retained.",
        )

        messages.success(
            request,
            "Client archived successfully.",
        )

        return redirect("clients:list")

    return render(
        request,
        "clients/confirm_archive.html",
        {"client": client},
    )

@login_required
@client_manage_required
@require_POST
@transaction.atomic
def client_restore(request, pk):

    client = get_object_or_404(
        Client.objects.select_for_update(),
        pk=pk,
        status=Client.Status.ARCHIVED,
    )

    client.status = Client.Status.PAUSED

    client.save(
        update_fields=["status", "updated_at"],
    )

    log_client_event(
        client,
        request.user,
        "Client restored",
        "Restored to paused status pending activation.",
    )

    messages.success(
        request,
        "Client restored as paused.",
    )

    return redirect(
        "clients:detail",
        pk=pk,
    )

# =====================================================
# NAP MANAGEMENT
# =====================================================

@login_required
@client_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def nap_edit(request, pk):

    client = editable_client(pk)

    nap = ClientNAP.objects.filter(
        client=client,
    ).first()

    if nap is None:

        nap = ClientNAP(client=client)

    form = ClientNAPForm(

        request.POST if request.method == "POST" else None,

        instance=nap,
    )

    if request.method == "POST" and form.is_valid():

        new_record = nap.pk is None

        if new_record or form.has_changed():

            record = form.save(commit=False)

            record.client = client

            record.approved_at = None

            record.approved_by = None

            record.save()

            log_client_event(
                client,
                request.user,
                "NAP draft saved",
                "Business information requires approval.",
            )

        messages.success(
            request,
            "NAP information saved.",
        )

        return redirect(
            detail_url(client, "nap"),
        )

    return render_form(
        request,
        form,
        "Business & NAP Information",
        (
            "Save official business information. "
            "Incomplete records remain drafts."
        ),
        detail_url(client, "nap"),
    )

@login_required
@client_manage_required
@require_POST
@transaction.atomic
def nap_approve(request, pk):

    client = editable_client(pk)

    nap = get_object_or_404(
        ClientNAP,
        client=client,
    )

    if not nap.is_ready:

        messages.error(
            request,
            (
                "Complete the business name, phone, website "
                "and public address or service area before approval."
            ),
        )

        return redirect(
            detail_url(client, "nap"),
        )

    if not nap.is_approved:

        nap.approved_at = timezone.now()

        nap.approved_by = request.user

        nap.save(
            update_fields=[
                "approved_at",
                "approved_by",
                "updated_at",
            ],
        )

        log_client_event(
            client,
            request.user,
            "NAP approved",
            "Administrator confirmed business information.",
        )

    messages.success(
        request,
        "NAP information approved.",
    )

    return redirect(
        detail_url(client, "nap"),
    )

# =====================================================
# TARGET KEYWORDS
# =====================================================

@login_required
@client_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def keyword_form(request, pk, target_id=None):

    client = editable_client(pk)

    if target_id is None:

        target = TargetKeyword(
            client=client,
        )

        title = "Add Target Keyword"

    else:

        target = get_object_or_404(
            TargetKeyword,
            client=client,
            pk=target_id,
        )

        title = "Edit Target Keyword"

    original_keyword = target.keyword

    original_url = target.target_url

    form = TargetKeywordForm(

        request.POST if request.method == "POST" else None,

        instance=target,

        client=client,
    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                record = form.save(commit=False)

                record.client = client

                record.save()

                if target_id is None:

                    description = (
                        f"Added target: {record.keyword}"
                    )

                else:

                    description = (
                        f"Previous: {original_keyword} — {original_url}. "
                        f"Current: {record.keyword} — {record.target_url}. "
                        f"Active: {record.is_active}."
                    )

                log_client_event(
                    client,
                    request.user,
                    "Target keyword saved",
                    description,
                )

        except IntegrityError:

            form.add_error(
                "keyword",
                "This keyword and URL already exist.",
            )

        else:

            messages.success(
                request,
                "Target keyword saved successfully.",
            )

            return redirect(
                detail_url(client, "keywords"),
            )

    return render_form(
        request,
        form,
        title,
        client.name,
        detail_url(client, "keywords"),
    )

# =====================================================
# MONTHLY ALLOCATIONS
# =====================================================

@login_required
@client_manage_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def allocation_form(request, pk, allocation_id=None):

    client = editable_client(pk)

    if allocation_id is None:

        allocation = MonthlyAllocation(
            client=client,
        )

        title = "Add Monthly Allocation"

    else:

        allocation = get_object_or_404(
            MonthlyAllocation,
            client=client,
            pk=allocation_id,
        )

        title = "Edit Monthly Allocation"

    old_target = allocation.target_links

    initial = {}

    if allocation_id is None:

        initial = {

            "month": timezone.localdate().replace(day=1),

            "target_links": client.standard_monthly_allocation,
        }

    form = MonthlyAllocationForm(

        request.POST if request.method == "POST" else None,

        instance=allocation,

        client=client,

        initial=initial,
    )

    if request.method == "POST" and form.is_valid():

        try:

            with transaction.atomic():

                record = form.save(commit=False)

                record.client = client

                if allocation_id is None:

                    record.created_by = request.user

                record.save()

                if allocation_id is None:

                    description = (
                        f"{record.month:%B %Y}: "
                        f"{record.target_links} backlinks."
                    )

                else:

                    description = (
                        f"{record.month:%B %Y}: "
                        f"target changed from {old_target} "
                        f"to {record.target_links}."
                    )

                log_client_event(
                    client,
                    request.user,
                    "Monthly allocation saved",
                    description,
                )

        except IntegrityError:

            form.add_error(
                "month",
                "An allocation already exists for this month.",
            )

        else:

            messages.success(
                request,
                "Monthly allocation saved.",
            )

            return redirect(
                detail_url(client, "allocations"),
            )

    return render_form(
        request,
        form,
        title,
        client.name,
        detail_url(client, "allocations"),
    )

# =====================================================
# FOUR-MONTH CAMPAIGN PLAN
# =====================================================

@login_required
@client_manage_required
@require_http_methods(["GET", "POST"])
def campaign_plan(request, pk):

    client = get_object_or_404(
        Client.objects.exclude(
            status=Client.Status.ARCHIVED,
        ),
        pk=pk,
    )

    start = (
        client.campaign_start
        or timezone.localdate()
    ).replace(day=1)

    form = CampaignPlanForm(

        request.POST if request.method == "POST" else None,

        initial={

            "start_month": start,

            "standard_links": client.standard_monthly_allocation,
        },
    )

    if request.method == "POST" and form.is_valid():

        try:

            create_campaign_plan(
                client=client,
                actor=request.user,
                start_month=form.cleaned_data["start_month"],
                standard_links=form.cleaned_data["standard_links"],
            )

        except (ValidationError, IntegrityError) as exc:

            if isinstance(exc, ValidationError):

                form.add_error(
                    None,
                    exc,
                )

            else:

                form.add_error(
                    None,
                    "Conflicting allocation. No plan was created.",
                )

        else:

            messages.success(
                request,
                "Four-month campaign plan created successfully.",
            )

            return redirect(
                detail_url(client, "allocations"),
            )

    return render_form(
        request,
        form,
        "Create Initial Campaign Plan",
        (
            "Month 1: 200%. Month 2: 50%. "
            "Month 3: 50%. Month 4: 100%. "
            "Existing monthly allocations will not be overwritten."
        ),
        detail_url(client, "allocations"),
    )