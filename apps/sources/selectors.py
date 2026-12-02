import hashlib
import json

from .google_api import (
    SourceError,
    spreadsheet_id_from_url,
)

from .models import (
    SourceConfig,
    SyncRun,
)


def source_signature(client, config):

    spreadsheet_id = spreadsheet_id_from_url(
        client.source_sheet_url,
    )

    data = {

        "spreadsheet_id": spreadsheet_id,

        "header_row": config.header_row,

        "header_overrides": config.header_overrides,

        "schema_version": 1,

    }

    if config.selected_worksheets:
        data["worksheet_names"] = sorted(
            config.selected_worksheets
        )

    encoded = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    return hashlib.sha256(
        encoded
    ).hexdigest()


def get_source_state(client):

    config = SourceConfig.objects.filter(
        client=client,
    ).first()

    latest = client.sync_runs.first()

    snapshot = None

    matching_latest = None

    signature = None

    if config and client.source_sheet_url:

        try:

            signature = source_signature(
                client,
                config,
            )

        except SourceError:

            pass

        if signature:

            matching_runs = client.sync_runs.filter(
                source_signature=signature,
            )

            matching_latest = matching_runs.first()

            snapshot = matching_runs.filter(
                status=SyncRun.Status.SUCCESS,
            ).first()

    if client.status == "archived":

        status = "Archived"

    elif not client.source_sheet_url:

        status = "No URL"

    elif config is None:

        status = "Not configured"

    elif not config.enabled:

        status = "Disabled"

    elif signature is None:

        status = "Invalid URL"

    elif latest and latest.status == SyncRun.Status.RUNNING:

        status = "Running"

    elif (
        matching_latest
        and matching_latest.status == SyncRun.Status.FAILED
    ):

        status = "Refresh failed"

    elif snapshot:

        status = "Synchronised"

    else:

        status = "Ready to test"

    return {

        "client": client,

        "config": config,

        "latest": latest,

        "snapshot": snapshot,

        "status": status,

        "stale": bool(
            snapshot and status != "Synchronised"
        ),

        "can_sync": bool(

            config

            and config.enabled

            and signature

            and client.status != "archived"

            and not (
                latest
                and latest.status == SyncRun.Status.RUNNING
            )

        ),

    }


def latest_successful_snapshot(client):

    return get_source_state(
        client
    )["snapshot"]