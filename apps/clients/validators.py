import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

def validate_web_url(value):

    if not value:
        return

    try:
        parsed = urlsplit(value)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError

    except ValueError:

        raise ValidationError(
            "Enter a valid HTTP or HTTPS website URL."
        )

def validate_google_sheet_url(value):

    if not value:
        return

    try:
        parsed = urlsplit(value)

        valid = (
            parsed.scheme == "https"
            and parsed.netloc.lower() == "docs.google.com"
            and re.fullmatch(
                r"/spreadsheets/d/[A-Za-z0-9_-]+(?:/edit/?)?",
                parsed.path,
            )
        )

    except ValueError:
        valid = False

    if not valid:

        raise ValidationError(
            "Enter a valid Google Sheets spreadsheet URL."
        )