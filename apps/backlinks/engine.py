import math
import re

from collections import Counter
from urllib.parse import urlsplit, urlunsplit

import tldextract

ANALYTICS_VERSION = 1

DOMAIN_LIMIT = 10

SPAM_SCREENING_THRESHOLD = 30

OTHER_TYPE = "Other / Unclassified"

DOMAIN_EXTRACTOR = tldextract.TLDExtract(
    suffix_list_urls=(),
    cache_dir=None,
    include_psl_private_domains=False,
)

def text_value(value):
    return "" if value is None else str(value).strip()

def normalize_text(value):
    return " ".join(
        text_value(value).casefold().split()
    )

def type_key(value):
    return re.sub(
        r"[^a-z0-9]",
        "",
        normalize_text(value),
    )

TYPE_GROUPS = {
    "Local Citation": (
        "Local Citation", "Local Citations",
        "Citation", "Citations",
        "Business Listing", "Business Listings",
    ),
    "Business Profile": (
        "Business Profile", "Business Profiles",
        "Profile", "Profile Creation",
        "Social Profile",
    ),
    "Guest Post": (
        "Guest Post", "Guest Posts",
        "Guest Posting", "Guesst Post",
    ),
    "Web 2.0": (
        "Web 2.0", "Web2", "Web 2",
    ),
    "Social Bookmarking": (
        "SBM", "Social Bookmarking",
        "Bookmarking",
    ),
    "Forum": (
        "Forum", "Forum Posting", "Forum Profile",
    ),
    "Q&A": (
        "Q&A", "Question Answer",
        "Question and Answer", "Quora",
    ),
    "Directory": (
        "Directory", "Directory Submission",
        "Web Directory",
    ),
    "Video": (
        "Video", "Video Submission", "Video Sharing",
    ),
    "Image Sharing": (
        "Image Sharing", "Image Submission",
    ),
    "Document Sharing": (
        "PDF", "PDF Submission",
        "Document Sharing", "Document Submission",
    ),
    "Press Release": (
        "Press Release", "Press Release Submission",
    ),
    "Classifieds": (
        "Classifieds", "Classified Ads",
        "Classified Submission",
    ),
    "Blog Comment": (
        "Blog Comment", "Blog Commenting",
    ),
    "Blog": (
        "Blog", "Blog Post",
    ),
    "Social Media": (
        "Social Media", "Social Sharing",
    ),
    "Industry Association": (
        "Industry Association", "Association",
        "Professional Membership",
    ),
    "Review": (
        "Review", "Review Posting",
    ),
}

TYPE_LOOKUP = {
    type_key(alias): category
    for category, aliases in TYPE_GROUPS.items()
    for alias in aliases
}

def classify_type(value):
    return TYPE_LOOKUP.get(
        type_key(value),
        OTHER_TYPE,
    )

def canonical_url(value):
    """
    Conservative URL normalisation for duplicate screening.
    Does not visit or verify websites.
    """

    raw = text_value(value)

    if not raw or any(c.isspace() for c in raw):
        return None

    try:
        parsed = urlsplit(raw)

        if (
            parsed.scheme.lower() not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None

        scheme = parsed.scheme.lower()

        host = (
            parsed.hostname
            .rstrip(".")
            .encode("idna")
            .decode("ascii")
            .lower()
        )

        if not host:
            return None

        port = parsed.port

        if ":" in host:
            host = f"[{host}]"

        if port is not None:
            if (scheme, port) not in (
                ("http", 80),
                ("https", 443),
            ):
                host = f"{host}:{port}"

        return urlunsplit((
            scheme,
            host,
            parsed.path or "/",
            parsed.query,
            "",
        ))

    except (ValueError, UnicodeError):
        return None

def referring_domain(url):
    if not url:
        return None

    host = urlsplit(url).hostname

    if not host:
        return None

    extracted = DOMAIN_EXTRACTOR(host)

    if not extracted.domain or not extracted.suffix:
        return None

    return f"{extracted.domain}.{extracted.suffix}"

def parse_score(value, spam=False):
    """
    Return (numeric value, error category).
    Scores use a 0-100 scale.
    """

    if isinstance(value, bool):
        return None, "invalid"

    raw = text_value(value)

    if not raw:
        return None, "missing"

    percent = raw.endswith("%")

    if percent and not spam:
        return None, "invalid"

    try:
        score = float(
            raw[:-1].strip() if percent else raw
        )
    except (ValueError, TypeError):
        return None, "invalid"

    if not math.isfinite(score) or not 0 <= score <= 100:
        return None, "invalid"

    # Unformatted Sheets percentage values may be fractions.
    # Do not guess whether 0.03 means 0.03% or 3%.

    if spam and not percent and 0 < score <= 1:
        return None, "ambiguous"

    return score, None

def build_target_index(client_id):
    from apps.clients.models import TargetKeyword

    result = {}

    rows = TargetKeyword.objects.filter(
        client_id=client_id,
        is_active=True,
    ).values_list(
        "pk",
        "keyword",
        "target_url",
    )

    for pk, keyword, url in rows:
        canonical = canonical_url(url)

        if canonical:
            result[
                (normalize_text(keyword), canonical)
            ] = str(pk)

    return result

class AnalyticsAccumulator:

    def __init__(self, approved_targets=None):
        self.approved_targets = approved_targets or {}

        # URLs remain in memory only during this refresh.
        self.seen_urls = set()

        self.cells = {}

    def get_cell(self, month, staff, category, day=None):
        key = (month, staff, category, day)

        if key not in self.cells:
            self.cells[key] = {
                "month": month,
                "day": day,
                "staff": staff,
                "category": category,
                "counts": Counter(),
                "flags": Counter(),
                "domains": Counter(),
                "targets": Counter(),
            }

        return self.cells[key]

    def add(
        self,
        record,
        staff_id=None,
        working_date=None,
        worksheet_year=None,
    ):
        month = (
            working_date.strftime("%Y-%m")
            if working_date
            else "undated"
        )

        if staff_id is not None:
            staff = str(staff_id)
        elif text_value(record.get("staff")):
            staff = "unmatched"
        else:
            staff = "blank"

        category = classify_type(
            record.get("link_type")
        )

        cell = self.get_cell(
            month,
            staff,
            category,
            working_date.isoformat() if working_date else "undated",
        )

        counts = cell["counts"]
        issues = set()

        counts["records"] += 1

        if staff == "unmatched":
            issues.add("unmatched_staff")

        if staff == "blank":
            issues.add("blank_staff")

        if working_date is None:
            issues.add("missing_or_invalid_date")

        elif (
            worksheet_year is not None
            and working_date.year != worksheet_year
        ):
            issues.add("worksheet_year_mismatch")

        if not text_value(record.get("week")):
            issues.add("missing_week")

        if category == OTHER_TYPE:
            issues.add("unclassified_type")

        if not text_value(record.get("company")):
            issues.add("missing_company")

        keyword = normalize_text(record.get("keyword"))
        target_url = canonical_url(record.get("target_url"))

        target_id = self.approved_targets.get(
            (keyword, target_url)
        )

        if not keyword:
            issues.add("missing_keyword")

        if not target_url:
            issues.add("missing_or_invalid_target_url")

        elif (
            keyword
            and self.approved_targets
            and target_id is None
        ):
            issues.add("not_in_current_target_list")

        website_url = canonical_url(
            record.get("website_url")
        )

        if website_url is None:
            issues.add("missing_or_invalid_website_url")

        raw_published = text_value(
            record.get("published_url")
        )

        published = canonical_url(raw_published)

        unique = False

        if not raw_published:
            counts["missing_published"] += 1
            issues.add("missing_published_url")

        elif not published:
            counts["invalid_published"] += 1
            issues.add("invalid_published_url")

        else:
            counts["published"] += 1

            if published in self.seen_urls:
                counts["duplicates"] += 1
                issues.add("duplicate_published_url")

            else:
                self.seen_urls.add(published)
                counts["unique_published"] += 1
                unique = True

        if published:
            domain = referring_domain(published)

            if not domain:
                issues.add("unresolved_domain")

            elif unique:
                cell["domains"][domain] += 1

                if domain.endswith(".au"):
                    counts["au_links"] += 1

            if website_url:
                website_domain = referring_domain(
                    website_url
                )

                if (
                    domain
                    and website_domain
                    and domain != website_domain
                ):
                    issues.add("website_domain_mismatch")

        if unique and target_id is not None:
            cell["targets"][target_id] += 1

        for field in ("da", "pa", "spam_score"):
            value, error = parse_score(
                record.get(field),
                spam=(field == "spam_score"),
            )

            if error:
                issues.add(f"{field}_{error}")
                continue

            if unique:
                counts[f"{field}_sum"] += value
                counts[f"{field}_count"] += 1

            if (
                field == "spam_score"
                and value > SPAM_SCREENING_THRESHOLD
            ):
                issues.add("high_spam_score")

        if issues:
            counts["flagged_records"] += 1

        for issue in issues:
            cell["flags"][issue] += 1

    def export(self):
        cells = []

        for cell in self.cells.values():
            cells.append({
                "month": cell["month"],
                "day": cell["day"],
                "staff": cell["staff"],
                "category": cell["category"],
                "counts": dict(cell["counts"]),
                "flags": dict(cell["flags"]),
                "domains": dict(cell["domains"]),
                "targets": dict(cell["targets"]),
            })

        return {
            "version": ANALYTICS_VERSION,
            "granularity": "day",
            "cells": cells,
        }