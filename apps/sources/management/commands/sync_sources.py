import time

from datetime import timedelta

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from django.db import transaction
from django.utils import timezone

from apps.clients.models import Client

from apps.sources.models import (
    SourceConfig,
    SyncRun,
)

from apps.sources.google_api import SourceError

from apps.sources.services import sync_client


class Command(BaseCommand):

    help = (
        "Synchronise authorised read-only Google Sheets "
        "sources and store aggregate snapshots."
    )

    def add_arguments(self, parser):

        parser.add_argument(

            "--client",

            type=int,

            help="Synchronise one client ID only.",

        )

        parser.add_argument(

            "--recover-run",

            type=int,

            help=(
                "Mark an interrupted run as failed. "
                "Use only after confirming its process has stopped."
            ),

        )

    @transaction.atomic
    def recover_run(self, run_id):

        try:

            run = SyncRun.objects.select_for_update().get(
                pk=run_id,
            )

        except SyncRun.DoesNotExist:

            raise CommandError(
                "Synchronisation run not found."
            )

        if run.status != SyncRun.Status.RUNNING:

            raise CommandError(
                "Only running jobs can be recovered."
            )

        cutoff = (
            timezone.now()
            - timedelta(minutes=30)
        )

        if run.started_at > cutoff:

            raise CommandError(
                "Recovery is restricted to runs older than 30 minutes."
            )

        run.status = SyncRun.Status.FAILED

        run.finished_at = timezone.now()

        run.error_message = (
            "Interrupted run recovered by administrator."
        )

        run.summary = {}

        run.save(
            update_fields=[

                "status",

                "finished_at",

                "error_message",

                "summary",

            ],
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Run #{run.pk} recovered."
            )
        )

    def handle(self, *args, **options):

        recovery = options.get("recover_run")

        client_id = options.get("client")

        if recovery is not None:

            if client_id is not None:

                raise CommandError(
                    "Use --recover-run separately."
                )

            self.recover_run(recovery)

            return

        queryset = SourceConfig.objects.filter(

            enabled=True,

        ).exclude(

            client__status=Client.Status.ARCHIVED,

        ).exclude(

            client__source_sheet_url="",

        ).select_related(

            "client",

        ).order_by(

            "client__name",

            "client_id",

        )

        if client_id is not None:

            queryset = queryset.filter(
                client_id=client_id,
            )

        configs = list(queryset)

        if not configs:

            if client_id is not None:

                raise CommandError(
                    "No enabled source found for that client."
                )

            self.stdout.write(
                "No enabled client sources found."
            )

            return

        success = 0

        failed = 0

        for config in configs:

            self.stdout.write(
                f"Refreshing: {config.client.name}"
            )

            try:

                run = sync_client(
                    config.client_id,
                )

            except SourceError as exc:

                failed += 1

                self.stderr.write(
                    str(exc)
                )

            else:

                if run.status == SyncRun.Status.SUCCESS:

                    success += 1

                    self.stdout.write(

                        self.style.SUCCESS(

                            f"Imported summary: "
                            f"{run.summary['records']} records."

                        )

                    )

                else:

                    failed += 1

                    self.stderr.write(
                        run.error_message
                    )

            time.sleep(1)

        self.stdout.write(

            f"Completed: {success} successful, "
            f"{failed} unsuccessful."

        )

        if failed:

            raise CommandError(
                "One or more sources were not refreshed."
            )