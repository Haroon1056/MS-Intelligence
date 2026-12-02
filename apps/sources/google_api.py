import re
import time

from pathlib import Path
from urllib.parse import urlsplit

import requests

from django.conf import settings

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account


# =====================================================
# GOOGLE API CONFIGURATION
# =====================================================

READ_ONLY_SCOPE = (
    "https://www.googleapis.com/auth/spreadsheets.readonly"
)

API_BASE = "https://sheets.googleapis.com/v4/spreadsheets"

YEAR_PATTERN = re.compile(r"(?<!\d)20\d{2}(?!\d)")


MONTH_NAMES = {
    "january", "february", "march", "april",
    "may", "june", "july", "august",
    "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul",
    "aug", "sep", "sept", "oct", "nov", "dec",
}


BACKLINK_NAMES = {
    "backlink",
    "backlinks",
    "backlinking",
    "backlink tracker",
    "backlinks tracker",
    "backlink report",
    "backlinks report",
    "backlinking report",
    "backlink data",
    "backlinks data",
    "link building",
    "link building report",
    "link building tracker",
}


RESERVED_TABS = {
    "client information",
    "nap citation info",
    "local citations",
    "backlink key",
}


class SourceError(Exception):
    """Safe application error without raw API content."""


# =====================================================
# SPREADSHEET URL VALIDATION
# =====================================================

def spreadsheet_id_from_url(value):

    try:
        parsed = urlsplit(value or "")

        match = re.fullmatch(
            r"/spreadsheets/d/([A-Za-z0-9_-]+)(?:/edit/?)?",
            parsed.path,
        )

        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != "docs.google.com"
            or not match
        ):
            raise ValueError

        return match.group(1)

    except ValueError:

        raise SourceError(
            "Register a valid Google Sheets URL first."
        ) from None


# =====================================================
# FLEXIBLE WORKSHEET NAME DETECTION
# =====================================================

def normalize_tab_title(title):

    value = re.sub(
        r"[^a-z0-9]+",
        " ",
        title.casefold(),
    )

    return " ".join(value.split())


def tab_year(title):

    years = YEAR_PATTERN.findall(title)

    if len(years) == 1:
        return int(years[0])

    return None


def is_backlink_tab(title):

    normalized = normalize_tab_title(title)

    if normalized in RESERVED_TABS:
        return False

    years = YEAR_PATTERN.findall(normalized)

    if len(years) > 1:
        return False

    words = normalized.split()

    words = [
        word
        for word in words
        if word not in MONTH_NAMES
        and not YEAR_PATTERN.fullmatch(word)
    ]

    return " ".join(words) in BACKLINK_NAMES


def is_permitted_tab(title, approved_titles=()):

    if normalize_tab_title(title) in RESERVED_TABS:
        return False

    if approved_titles:
        return title in approved_titles

    return is_backlink_tab(title)


# =====================================================
# APPROVED SPREADSHEET COLUMN RANGES
# =====================================================

def allowed_ranges(
    title,
    start,
    end,
    layout="legacy",
    approved_titles=(),
):

    if not is_permitted_tab(
        title,
        approved_titles,
    ):
        raise SourceError(
            "This worksheet is not approved for backlink processing."
        )

    if not 1 <= start <= end:
        raise SourceError(
            "Invalid spreadsheet row range."
        )

    layouts = {
        "legacy": ("B", "I"),
        "shifted": ("A", "H"),
    }

    if layout not in layouts:
        raise SourceError(
            "Unsupported spreadsheet layout."
        )

    first_column, last_column = layouts[layout]

    escaped = title.replace("'", "''")

    return [
        f"'{escaped}'!{first_column}{start}:{last_column}{end}",
        f"'{escaped}'!M{start}:P{end}",
    ]


# =====================================================
# GOOGLE SHEETS READER
# =====================================================

class GoogleSheetsReader:

    def __init__(
        self,
        spreadsheet_id,
        worksheet_names=(),
    ):

        self.spreadsheet_id = spreadsheet_id

        self.worksheet_names = tuple(
            worksheet_names
        )

        self.session = None

    # -------------------------------------------------
    # GOOGLE AUTHENTICATION
    # -------------------------------------------------

    def __enter__(self):

        filename = settings.GOOGLE_SHEETS_CREDENTIALS_FILE

        if not filename or not Path(filename).is_file():

            raise SourceError(
                "Google credentials file is not configured."
            )

        try:

            credentials = (
                service_account.Credentials
                .from_service_account_file(
                    filename,
                    scopes=[READ_ONLY_SCOPE],
                )
            )

            self.session = AuthorizedSession(
                credentials,
                refresh_timeout=20,
            )

        except (OSError, ValueError, GoogleAuthError):

            raise SourceError(
                "Unable to load Google service account credentials."
            ) from None

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        if self.session is not None:
            self.session.close()

    # -------------------------------------------------
    # GOOGLE API REQUEST ENGINE
    # -------------------------------------------------

    def _get(self, suffix="", params=None):

        url = (
            f"{API_BASE}/"
            f"{self.spreadsheet_id}"
            f"{suffix}"
        )

        for attempt in range(3):

            try:

                with self.session.get(
                    url,
                    params=params,
                    timeout=(5, 25),
                    allow_redirects=False,
                ) as response:

                    status = response.status_code

                    if status == 200:
                        return response.json()

                    if status in (401, 403):

                        raise SourceError(
                            "Google access denied. Check API "
                            "enablement and authorised Viewer access."
                        )

                    if status == 404:

                        raise SourceError(
                            "Spreadsheet not found or not accessible."
                        )

                    if status in (
                        429,
                        500,
                        502,
                        503,
                        504,
                    ):

                        if attempt < 2:

                            time.sleep(2 ** attempt)
                            continue

                        raise SourceError(
                            "Google API is busy or its quota "
                            "was reached. Retry later."
                        )

                    raise SourceError(
                        f"Google API request failed (HTTP {status})."
                    )

            except GoogleAuthError:

                raise SourceError(
                    "Google authentication failed."
                ) from None

            except (requests.RequestException, ValueError):

                if attempt < 2:

                    time.sleep(2 ** attempt)
                    continue

                raise SourceError(
                    "Google API connection or response failed."
                ) from None

        raise SourceError(
            "Google API request could not be completed."
        )

    # -------------------------------------------------
    # AUTOMATIC WORKSHEET DISCOVERY
    # -------------------------------------------------

    def metadata(self):

        data = self._get(
            params={
                "fields": (
                    "sheets(properties("
                    "sheetId,title,sheetType,"
                    "gridProperties(rowCount,columnCount)))"
                ),
                "includeGridData": "false",
            }
        )

        tabs = []

        for sheet in data.get("sheets", []):

            properties = sheet.get(
                "properties",
                {},
            )

            title = properties.get("title", "")

            if not is_permitted_tab(
                title,
                self.worksheet_names,
            ):
                continue

            if properties.get("sheetType") != "GRID":

                raise SourceError(
                    "A selected worksheet is not a standard grid."
                )

            grid = properties.get(
                "gridProperties",
                {},
            )

            rows = grid.get("rowCount", 0)

            columns = grid.get("columnCount", 0)

            if rows < 1 or columns < 16:

                raise SourceError(
                    f"{title}: required columns are missing."
                )

            tabs.append({
                "title": title,
                "year": tab_year(title),
                "row_count": rows,
            })

        # Verify explicitly selected worksheet names.

        if self.worksheet_names:

            found = {
                tab["title"]
                for tab in tabs
            }

            if set(self.worksheet_names) - found:

                raise SourceError(
                    "One or more selected worksheets are "
                    "missing or not permitted."
                )

        if not tabs:

            raise SourceError(
                "No supported Backlinks worksheets found. "
                "Configure exact worksheet names if necessary."
            )

        tabs.sort(
            key=lambda item: (
                item["year"] or 0,
                item["title"],
            )
        )

        if len(tabs) > settings.SHEETS_MAX_TABS:

            raise SourceError(
                "The worksheet count exceeds "
                "the configured source limit."
            )

        total_rows = sum(
            tab["row_count"]
            for tab in tabs
        )

        if total_rows > settings.SHEETS_MAX_GRID_ROWS:

            raise SourceError(
                "Spreadsheet grid exceeds "
                "the configured row limit."
            )

        return tabs

    # -------------------------------------------------
    # READ APPROVED WORKSHEET ROWS
    # -------------------------------------------------

    def read_rows(
        self,
        title,
        start,
        end,
        formatted=False,
        layout="legacy",
    ):

        ranges = allowed_ranges(
            title,
            start,
            end,
            layout=layout,
            approved_titles=self.worksheet_names,
        )

        params = [
            ("ranges", ranges[0]),
            ("ranges", ranges[1]),
            ("majorDimension", "ROWS"),
            (
                "valueRenderOption",
                (
                    "FORMATTED_VALUE"
                    if formatted
                    else "UNFORMATTED_VALUE"
                ),
            ),
        ]

        if not formatted:

            params.append(
                (
                    "dateTimeRenderOption",
                    "SERIAL_NUMBER",
                )
            )

        data = self._get(
            "/values:batchGet",
            params=params,
        )

        blocks = data.get(
            "valueRanges",
            [],
        )

        if len(blocks) != 2:

            raise SourceError(
                "Google returned an unexpected range structure."
            )

        left = blocks[0].get("values", [])

        right = blocks[1].get("values", [])

        count = max(
            len(left),
            len(right),
        )

        if count > end - start + 1:

            raise SourceError(
                "Google returned unexpected row counts."
            )

        for index in range(count):

            first = (
                left[index]
                if index < len(left)
                else []
            )

            second = (
                right[index]
                if index < len(right)
                else []
            )

            if len(first) > 8 or len(second) > 4:

                raise SourceError(
                    "Unexpected spreadsheet column count."
                )

            # Preserve row alignment.
            # Never request credential columns J:L.

            first = list(first) + [""] * (
                8 - len(first)
            )

            second = list(second) + [""] * (
                4 - len(second)
            )

            yield start + index, first + second