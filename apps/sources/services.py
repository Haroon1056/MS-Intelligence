from django.db import transaction
from django.utils import timezone

from apps.clients.models import Client

from .models import (
    SourceConfig,
    SyncRun,
)

from .google_api import (
    GoogleSheetsReader,
    SourceError,
    spreadsheet_id_from_url,
)

from .parser import (
    inspect_source,
    build_snapshot,
)

from .selectors import source_signature


def configured_source(client):

    if client.status == Client.Status.ARCHIVED:

        raise SourceError(
            "Archived clients cannot be synchronised."
        )

    spreadsheet_id = spreadsheet_id_from_url(
        client.source_sheet_url,
    )

    config = SourceConfig.objects.filter(
        client=client,
    ).first()

    if config is None:

        raise SourceError(
            "Configure the data source before synchronisation."
        )

    if not config.enabled:

        raise SourceError(
            "This data source is disabled."
        )

    return config, spreadsheet_id


def test_source_connection(client):

    config, spreadsheet_id = configured_source(
        client,
    )

    with GoogleSheetsReader(
        spreadsheet_id,
        worksheet_names=config.selected_worksheets,
    ) as reader:
        return inspect_source(reader, config)


@transaction.atomic
def begin_sync(client_id, actor=None):

    client = Client.objects.select_for_update().get(
        pk=client_id,
    )

    config, spreadsheet_id = configured_source(
        client,
    )

    if SyncRun.objects.filter(

        client=client,

        status=SyncRun.Status.RUNNING,

    ).exists():

        raise SourceError(
            "A synchronisation is already running for this client."
        )

    signature = source_signature(
        client,
        config,
    )

    run = SyncRun.objects.create(

        client=client,

        requested_by=actor,

        source_signature=signature,

        status=SyncRun.Status.RUNNING,

    )

    return run, config, spreadsheet_id


@transaction.atomic
def finish_sync(run_id, summary=None, error=""):

    reference = SyncRun.objects.only(
        "client_id",
    ).get(
        pk=run_id,
    )

    client = Client.objects.select_for_update().get(
        pk=reference.client_id,
    )

    run = SyncRun.objects.select_for_update().get(
        pk=run_id,
    )

    # A recovered/interrupted run must never publish later.

    if run.status != SyncRun.Status.RUNNING:

        return run

    if not error:

        try:

            config, _ = configured_source(client)

            signature = source_signature(
                client,
                config,
            )

            if signature != run.source_signature:

                raise SourceError(
                    "Source configuration changed during refresh."
                )

        except SourceError as exc:

            error = str(exc)

    run.finished_at = timezone.now()

    if error:

        run.status = SyncRun.Status.FAILED

        run.error_message = error[:500]

        run.summary = {}

    else:

        run.status = SyncRun.Status.SUCCESS

        run.summary = summary or {}

        run.error_message = ""

    run.save(
        update_fields=[

            "status",

            "finished_at",

            "summary",

            "error_message",

        ],
    )

    return run


def sync_client(client_id, actor=None):

    run, config, spreadsheet_id = begin_sync(

        client_id,

        actor=actor,

    )

    try:

        with GoogleSheetsReader(
            spreadsheet_id,
            worksheet_names=config.selected_worksheets,
        ) as reader:
            summary = build_snapshot(reader, config)

    except SourceError as exc:

        return finish_sync(

            run.pk,

            error=str(exc),

        )

    except Exception:

        # Do not store raw API responses, row values,
        # credentials or exception representations.

        return finish_sync(

            run.pk,

            error=(
                "Unexpected processing error. "
                "Administrator review required."
            ),

        )

    return finish_sync(

        run.pk,

        summary=summary,

    )