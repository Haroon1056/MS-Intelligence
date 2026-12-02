from datetime import date

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from apps.clients.models import (
    Client,
    MonthlyAllocation,
    TargetKeyword,
)

from apps.clients.permissions import client_view_required
from apps.staff.models import StaffProfile

from .engine import TYPE_GROUPS, OTHER_TYPE
from .selectors import (
    load_analytics_sources,
    aggregate_analytics,
)

@login_required
@client_view_required
@never_cache
def backlink_dashboard(request):

    all_clients = list(
        Client.objects.exclude(
            status=Client.Status.ARCHIVED
        ).order_by("name")
    )

    client_filter = request.GET.get("client", "")
    month_filter = request.GET.get("month", "")
    staff_filter = request.GET.get("staff", "")
    category_filter = request.GET.get("category", "")

    if client_filter not in {
        str(client.pk) for client in all_clients
    }:
        client_filter = ""

    clients = [
        client
        for client in all_clients
        if not client_filter
        or str(client.pk) == client_filter
    ]

    client_ids = [
        client.pk for client in clients
    ]

    categories = sorted(
        [*TYPE_GROUPS.keys(), OTHER_TYPE]
    )

    if category_filter not in categories:
        category_filter = ""

    profiles = list(
        StaffProfile.objects.order_by(
            "display_name"
        )
    )

    staff_names = {
        str(profile.pk): profile.display_name
        for profile in profiles
    }

    staff_names.update({
        "blank": "Missing staff name",
        "unmatched": "Unmatched staff",
    })

    if staff_filter not in staff_names:
        staff_filter = ""

    sources, coverage = load_analytics_sources(
        clients
    )

    months = set()

    for source in sources:
        for cell in source["analytics"]["cells"]:
            months.add(cell["month"])

    allocations = MonthlyAllocation.objects.filter(
        client_id__in=client_ids
    )

    for month in allocations.values_list(
        "month",
        flat=True,
    ):
        months.add(month.strftime("%Y-%m"))

    if month_filter not in months:
        month_filter = ""

    month_options = sorted(
        [
            month for month in months
            if month != "undated"
        ],
        reverse=True,
    )

    if "undated" in months:
        month_options.append("undated")

    stats = aggregate_analytics(
        sources=sources,
        month=month_filter,
        staff=staff_filter,
        category=category_filter,
    )

    staff_summary = [
        {
            "name": staff_names.get(
                staff_id,
                f"Staff ID {staff_id}",
            ),
            "count": count,
        }
        for staff_id, count in stats["staff"].items()
    ]

    staff_summary.sort(
        key=lambda item: (
            -item["count"],
            item["name"],
        )
    )

    target_ids = [
        int(key)
        for key in stats["target_counts"]
        if key.isdigit()
    ]

    keywords = TargetKeyword.objects.filter(
        pk__in=target_ids,
        client_id__in=client_ids,
    ).select_related("client")

    keyword_summary = [
        {
            "client": target.client.name,
            "keyword": target.keyword,
            "target_url": target.target_url,
            "count": stats["target_counts"][
                str(target.pk)
            ],
        }
        for target in keywords
    ]

    keyword_summary.sort(
        key=lambda item: -item["count"]
    )

    allocation_target = None
    allocation_coverage = 0
    allocation_percentage = None

    # The client-wide allocation must not be used as
    # an individual staff or category-specific target.

    if (
        month_filter
        and month_filter != "undated"
        and not staff_filter
        and not category_filter
    ):
        selected_month = date.fromisoformat(
            month_filter + "-01"
        )

        target_values = list(
            allocations.filter(
                month=selected_month
            ).values_list(
                "target_links",
                flat=True,
            )
        )

        allocation_coverage = len(target_values)

        if target_values:
            allocation_target = sum(target_values)

        complete_coverage = (
            bool(clients)
            and len(sources) == len(clients)
            and allocation_coverage == len(clients)
            and all(
                row["status"] == "Synchronised"
                for row in coverage
            )
        )

        if complete_coverage and allocation_target:
            allocation_percentage = round(
                stats["unique_published"]
                / allocation_target * 100,
                1,
            )

    for item in stats["categories"]:
        item["percentage"] = round(
            item["count"] / stats["records"] * 100,
            1,
        ) if stats["records"] else 0

    context = {
        "all_clients": all_clients,
        "client_filter": client_filter,
        "month_filter": month_filter,
        "staff_filter": staff_filter,
        "category_filter": category_filter,
        "month_options": month_options,
        "staff_names": staff_names,
        "categories": categories,
        "stats": stats,
        "staff_summary": staff_summary,
        "keyword_summary": keyword_summary[:25],
        "keyword_count": len(keyword_summary),
        "domain_rows": stats["domains"][:25],
        "domain_count": len(stats["domains"]),
        "limit_warnings": stats[
            "domain_limit_warnings"
        ][:25],
        "limit_warning_count": len(
            stats["domain_limit_warnings"]
        ),
        "coverage": coverage,
        "source_count": len(sources),
        "selected_client_count": len(clients),
        "has_analytics": bool(sources),
        "allocation_target": allocation_target,
        "allocation_coverage": allocation_coverage,
        "allocation_percentage": allocation_percentage,
    }

    return render(
        request,
        "backlinks/index.html",
        context,
    )