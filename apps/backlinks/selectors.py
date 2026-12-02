from collections import Counter

from apps.sources.selectors import get_source_state

from .engine import (
    ANALYTICS_VERSION,
    DOMAIN_LIMIT,
)

FLAG_LABELS = {
    "unmatched_staff": "Unmatched staff name",
    "blank_staff": "Missing staff name",
    "missing_or_invalid_date": "Missing or invalid date",
    "worksheet_year_mismatch": "Worksheet year mismatch",
    "missing_week": "Missing working week",
    "unclassified_type": "Unrecognised backlink type",
    "missing_company": "Missing company name",
    "missing_keyword": "Missing target keyword",
    "missing_or_invalid_target_url": "Missing or invalid target URL",
    "not_in_current_target_list": "Not in current target list",
    "missing_or_invalid_website_url": "Missing or invalid website URL",
    "missing_published_url": "Missing published URL",
    "invalid_published_url": "Invalid published URL",
    "duplicate_published_url": "Possible duplicate published URL",
    "unresolved_domain": "Unable to identify referring domain",
    "website_domain_mismatch": "Website and published domain differ",
    "high_spam_score": "Spam Score above screening threshold",
    "da_missing": "Missing Domain Authority",
    "da_invalid": "Invalid Domain Authority",
    "pa_missing": "Missing Page Authority",
    "pa_invalid": "Invalid Page Authority",
    "spam_score_missing": "Missing Spam Score",
    "spam_score_invalid": "Invalid Spam Score",
    "spam_score_ambiguous": "Ambiguous Spam Score format",
}

def load_analytics_sources(clients):
    sources = []
    coverage = []

    for client in clients:
        state = get_source_state(client)

        snapshot = state["snapshot"]
        config = state["config"]

        analytics = (
            snapshot.summary.get("analytics", {})
            if snapshot
            else {}
        )

        available = bool(
            snapshot
            and config
            and config.enabled
            and analytics.get("version") == ANALYTICS_VERSION
        )

        coverage.append({
            "client": client,
            "status": state["status"],
            "available": available,
            "stale": state["stale"],
            "refreshed_at": (
                snapshot.finished_at
                if snapshot
                else None
            ),
        })

        if available:
            sources.append({
                "client_id": client.pk,
                "client_name": client.name,
                "analytics": analytics,
            })

    return sources, coverage

def matches_filters(cell, month="", staff="", category=""):
    if month and cell["month"] != month:
        return False

    if staff and cell["staff"] != staff:
        return False

    if category and cell["category"] != category:
        return False

    return True

def aggregate_analytics(
    sources,
    month="",
    staff="",
    category="",
    *,
    start=None, end=None, staff_ids=(), categories_selected=(),
):
    totals = Counter()
    flags = Counter()

    categories = Counter()
    months = Counter()
    staff_records = Counter()

    filtered_domains = Counter()
    historical_domains = Counter()

    target_counts = Counter()
    days = Counter()
    skipped_legacy = set()

    client_names = {}

    for source in sources:
        client_id = source["client_id"]
        client_names[client_id] = source["client_name"]

        if (start or end) and source["analytics"].get("granularity") != "day":
            skipped_legacy.add(client_id)
        for cell in source["analytics"]["cells"]:

            for domain, count in cell["domains"].items():
                historical_domains[
                    (client_id, domain)
                ] += count

            if not matches_filters(
                cell,
                month,
                staff,
                category,
            ):
                continue

            if staff_ids and cell["staff"] not in staff_ids:
                continue
            if categories_selected and cell["category"] not in categories_selected:
                continue
            if start or end:
                day = cell.get("day")
                if day is None:
                    skipped_legacy.add(client_id)
                    continue
                if day == "undated" or (start and day < start) or (end and day > end):
                    continue
            counts = cell["counts"]
            records = counts.get("records", 0)

            totals.update(counts)
            flags.update(cell["flags"])

            categories[cell["category"]] += records

            months[cell["month"]] += records
            if cell.get("day"):
                days[cell["day"]] += records

            staff_records[cell["staff"]] += records

            target_counts.update(cell["targets"])

            for domain, count in cell["domains"].items():
                filtered_domains[
                    (client_id, domain)
                ] += count

    averages = {}

    for field in ("da", "pa", "spam_score"):
        count = totals[f"{field}_count"]

        averages[field] = (
            round(totals[f"{field}_sum"] / count, 1)
            if count
            else None
        )

    domain_rows = []

    for (client_id, domain), count in (
        filtered_domains.most_common()
    ):
        historical_count = historical_domains[
            (client_id, domain)
        ]

        domain_rows.append({
            "client": client_names[client_id],
            "domain": domain,
            "count": count,
            "historical_count": historical_count,
            "over_limit": historical_count > DOMAIN_LIMIT,
        })

    limit_warnings = []

    for (client_id, domain), count in (
        historical_domains.most_common()
    ):
        if count > DOMAIN_LIMIT:
            limit_warnings.append({
                "client": client_names[client_id],
                "domain": domain,
                "count": count,
                "excess": count - DOMAIN_LIMIT,
            })

    unique_count = totals["unique_published"]

    return {
        "records": totals["records"],
        "days": [{"day": day, "count": count} for day,count in sorted(days.items())],
        "legacy_skipped": len(skipped_legacy),
        "published": totals["published"],
        "unique_published": unique_count,
        "duplicates": totals["duplicates"],
        "missing_published": totals["missing_published"],
        "invalid_published": totals["invalid_published"],
        "flagged_records": totals["flagged_records"],
        "au_links": totals["au_links"],
        "au_percentage": (
            round(totals["au_links"] / unique_count * 100, 1)
            if unique_count
            else None
        ),
        "unique_domains": len({
            domain
            for _, domain in filtered_domains
        }),
        "averages": averages,
        "metric_counts": {
            field: totals[f"{field}_count"]
            for field in ("da", "pa", "spam_score")
        },
        "categories": [
            {"name": name, "count": count}
            for name, count in categories.most_common()
        ],
        "months": [
            {"month": name, "count": count}
            for name, count in sorted(
                months.items(),
                key=lambda item: (
                    item[0] == "undated",
                    item[0],
                ),
            )
        ],
        "staff": dict(staff_records),
        "flags": [
            {
                "label": FLAG_LABELS.get(
                    key,
                    key.replace("_", " ").capitalize(),
                ),
                "count": count,
            }
            for key, count in flags.most_common()
        ],
        "domains": domain_rows,
        "domain_limit_warnings": limit_warnings,
        "target_counts": dict(target_counts),
    }