import math
import re

from collections import Counter
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from django.conf import settings

from apps.staff.models import (
    StaffProfile,
    StaffAlias,
    normalize_staff_name,
)

from .google_api import SourceError

from apps.backlinks.engine import (
    AnalyticsAccumulator,
    build_target_index,
)

FIELD_NAMES = (
    "staff",
    "date",
    "week",
    "link_type",
    "company",
    "keyword",
    "target_url",
    "website_url",
    "published_url",
    "da",
    "pa",
    "spam_score",
)


COLUMN_LETTERS = (
    "B", "C", "D", "E",
    "F", "G", "H", "I",
    "M", "N", "O", "P",
)


HEADER_ALIASES = (

    {
        "staff",
        "staff name",
        "staff member",
        "employee name",
        "backlinker",
        "backlinker name",
        "name",
    },

    {
        "date",
        "working date",
        "work date",
    },

    {
        "week",
        "working week",
        "work week",
    },

    {
        "backlink type",
        "type of backlink",
        "type of backlinks",
        "link type",
        "type",
    },

    {
        "company name",
        "business name",
        "company",
        "client name",
    },

    {
        "keyword",
        "target keyword",
        "target keywords",
        "keywords",
    },

    {
        "target url",
        "target website url",
        "landing page",
        "landing page url",
        "url",
    },

    {
        "website url",
        "website",
        "submission website",
        "submission url",
        "referring website",
    },

    {
        "published link",
        "published url",
        "published backlink",
        "backlink url",
        "live link",
        "live url",
        "backlink",
        "backlink created",
        "link created",
    },

    {
        "da",
        "domain authority",
        "domain authority da",
        "da domain authority",
    },

    {
        "pa",
        "page authority",
        "page authority pa",
        "pa page authority",
    },

    {
        "spam score",
        "spam",
        "ss",
        "spam score percentage",
    },

)


def clean_text(value):

    if value is None:
        return ""

    return str(value).strip()


def normalize_header(value):

    text = clean_text(value).casefold()

    text = re.sub(
        r"[^a-z0-9]+",
        " ",
        text,
    )

    return " ".join(text.split())


def header_matches(values):

    if len(values) != len(FIELD_NAMES):
        return False

    return all(
        normalize_header(value) in aliases
        for value, aliases in zip(
            values,
            HEADER_ALIASES,
        )
    )


def validate_header(values, title):

    if len(values) != len(FIELD_NAMES):

        raise SourceError(
            f"{title}: incomplete configured header row."
        )

    invalid_columns = [

        column

        for column, value, aliases in zip(
            COLUMN_LETTERS,
            values,
            HEADER_ALIASES,
        )

        if normalize_header(value) not in aliases

    ]

    if invalid_columns:

        raise SourceError(
            f"{title}: header mismatch in columns "
            + ", ".join(invalid_columns)
            + ". Verify the header row and approved layout."
        )


def parse_working_date(value):

    result = None

    if isinstance(value, datetime):

        result = value.date()

    elif isinstance(value, date):

        result = value

    elif (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
    ):

        try:

            if math.isfinite(value):

                result = (
                    date(1899, 12, 30)
                    + timedelta(days=int(value))
                )

        except (OverflowError, ValueError):

            return None

    else:

        text = clean_text(value)

        # Australian reporting format: day/month/year.

        for pattern in (
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%d.%m.%Y",
            "%d %b %Y",
            "%d %B %Y",
            "%d/%m/%y",
            "%d-%m-%y",
        ):

            try:

                result = datetime.strptime(
                    text,
                    pattern,
                ).date()

                break

            except ValueError:

                continue

    if result and 2000 <= result.year <= 2100:

        return result

    return None


def is_web_url(value):

    try:

        parsed = urlsplit(
            clean_text(value)
        )

        return bool(

            parsed.scheme in ("https", "http")

            and parsed.hostname

            and parsed.username is None

            and parsed.password is None

        )

    except ValueError:

        return False


def build_staff_index():

    aliases = {

        normalized: staff_id

        for normalized, staff_id in (
            StaffAlias.objects.filter(
                is_active=True,
            ).values_list(
                "normalized_name",
                "staff_id",
            )
        )

    }

    emails = {

        normalize_staff_name(email): staff_id

        for email, staff_id in (
            StaffProfile.objects.values_list(
                "user__email",
                "pk",
            )
        )

    }

    return {
        "aliases": aliases,
        "emails": emails,
    }


def find_staff_id(value, staff_index):

    key = normalize_staff_name(
        clean_text(value)
    )

    if not key:
        return None

    if "@" in key:

        return staff_index["emails"].get(key)

    return staff_index["aliases"].get(key)


def looks_like_backlink(record):

    # Recognise incomplete backlink records too,
    # while excluding most blank rows and headings.

    if any(

        is_web_url(record[field])

        for field in (
            "target_url",
            "website_url",
            "published_url",
        )

    ):

        return True

    keyword = clean_text(record["keyword"])

    staff = clean_text(record["staff"])

    link_type = clean_text(record["link_type"])

    company = clean_text(record["company"])

    return bool(

        (keyword and (staff or link_type))

        or (staff and link_type and company)

    )

def detect_layout(reader, title, header_row):

    # Check the original spreadsheet layout.

    legacy_rows = list(

        reader.read_rows(

            title,

            header_row,

            header_row,

            formatted=True,

            layout="legacy",

        )

    )

    if not legacy_rows:

        raise SourceError(
            f"{title}: header row is empty."
        )

    legacy_values = legacy_rows[0][1]

    if header_matches(legacy_values):

        return "legacy"

    # Check whether Date through Website URL
    # have shifted one column to the left.

    if len(legacy_values) == 12:

        shifted_fields_match = all(

            normalize_header(value) in aliases

            for value, aliases in zip(

                legacy_values[:7],

                HEADER_ALIASES[1:8],

            )

        )

        published_fields_match = all(

            normalize_header(value) in aliases

            for value, aliases in zip(

                legacy_values[8:12],

                HEADER_ALIASES[8:12],

            )

        )

        if shifted_fields_match and published_fields_match:

            shifted_rows = list(

                reader.read_rows(

                    title,

                    header_row,

                    header_row,

                    formatted=True,

                    layout="shifted",

                )

            )

            if shifted_rows:

                shifted_values = shifted_rows[0][1]

                if header_matches(shifted_values):

                    return "shifted"

                raise SourceError(

                    f"{title}: shifted layout detected, "
                    "but column A or another required header "
                    "could not be validated."

                )

    # Reject unknown layouts rather than guessing.

    validate_header(
        legacy_values,
        title,
    )

    raise SourceError(

        f"{title}: unable to identify a supported layout."

    )


def inspect_source(reader, config):

    tabs = reader.metadata()

    overrides = config.header_overrides or {}

    if not isinstance(overrides, dict):

        raise SourceError(
            "Invalid header override configuration."
        )

    known_titles = {
        tab["title"] for tab in tabs
    }

    if set(overrides) - known_titles:

        raise SourceError(
            "A header override refers to a missing worksheet."
        )

    for tab in tabs:

        header = overrides.get(

            tab["title"],

            config.header_row,

        )

        if (

            type(header) is not int

            or not 1 <= header <= 100

            or header > tab["row_count"]

        ):

            raise SourceError(
                f"{tab['title']}: invalid header row."
            )

        layout = detect_layout(

            reader,

            tab["title"],

            header,

        )

        tab["header_row"] = header

        tab["layout"] = layout

    return tabs


def iter_tab_records(reader, tab):

    start = tab["header_row"] + 1

    chunk = settings.SHEETS_CHUNK_ROWS

    layout = tab["layout"]

    if chunk < 1:

        raise SourceError(
            "Invalid spreadsheet chunk size."
        )

    for first in range(

        start,

        tab["row_count"] + 1,

        chunk,

    ):

        last = min(

            first + chunk - 1,

            tab["row_count"],

        )

        for row_number, values in reader.read_rows(

            tab["title"],

            first,

            last,

            layout=layout,

        ):

            if not any(

                clean_text(value)

                for value in values

            ):

                continue

            if header_matches(values):

                continue

            record = dict(

                zip(FIELD_NAMES, values)

            )

            if not looks_like_backlink(record):

                yield row_number, None

                continue

            yield row_number, record


def build_snapshot(reader, config):

    # Validate every discovered tab before reading body rows.

    tabs = inspect_source(
        reader,
        config,
    )

    staff_index = build_staff_index()

    analytics = AnalyticsAccumulator(
        approved_targets=build_target_index(
            config.client_id
        )
    )

    totals = Counter({

        "records": 0,

        "published": 0,

        "missing_published": 0,

        "invalid_published": 0,

        "matched_staff": 0,

        "unmatched_staff": 0,

        "blank_staff": 0,

        "dated": 0,

        "undated": 0,

        "year_mismatch": 0,

        "skipped": 0,

    })

    month_counts = Counter()

    staff_counts = Counter()

    tab_summaries = []

    for tab in tabs:

        counts = Counter({

            key: 0 for key in totals

        })

        for row_number, record in iter_tab_records(
            reader,
            tab,
        ):

            if record is None:

                counts["skipped"] += 1

                continue

            counts["records"] += 1

            published = clean_text(
                record["published_url"]
            )

            if not published:

                counts["missing_published"] += 1

            elif is_web_url(published):

                counts["published"] += 1

            else:

                counts["invalid_published"] += 1

            staff_id = find_staff_id(

                record["staff"],

                staff_index,

            )

            if staff_id is not None:

                counts["matched_staff"] += 1

                staff_counts[str(staff_id)] += 1

            elif clean_text(record["staff"]):

                counts["unmatched_staff"] += 1

            else:

                counts["blank_staff"] += 1

            working_date = parse_working_date(
                record["date"]
            )

            if working_date is None:
                counts["undated"] += 1

            else:
                counts["dated"] += 1

                month_counts[
                    working_date.strftime("%Y-%m")
                ] += 1

                if (
                    tab["year"] is not None
                    and working_date.year != tab["year"]
                ):
                    counts["year_mismatch"] += 1

            analytics.add(
                record=record,
                staff_id=staff_id,
                working_date=working_date,
                worksheet_year=tab["year"],
            )

        totals.update(counts)

        tab_summaries.append({

            "title": tab["title"],

            "year": tab["year"],

            "header_row": tab["header_row"],

            "layout": tab["layout"],

            **dict(counts),

        })

    # Detect obvious header or worksheet changes during the read.

    final_tabs = inspect_source(
        reader,
        config,
    )

    if final_tabs != tabs:

        raise SourceError(
            "Worksheet structure changed during synchronisation. "
            "Please retry."
        )

    return {
        "schema_version": 1,
        **dict(totals),
        "tab_count": len(tabs),
        "tabs": tab_summaries,
        "months": dict(sorted(month_counts.items())),
        "staff": dict(staff_counts),
        "analytics": analytics.export(),
    }