from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from apps.core.citation_import import import_citation_csv, MAX_BYTES

class Command(BaseCommand):
    help = 'Import a local citation CSV; no Google Sheets access. New sites are unapproved by default.'
    def add_arguments(self, parser):
        parser.add_argument('filename')
        parser.add_argument('--approve', action='store_true')
    def handle(self, *args, **opts):
        try:
            with open(opts['filename'], 'rb') as f:
                raw = f.read(MAX_BYTES + 1)
        except OSError as exc:
            raise CommandError('Cannot open the CSV file. Check the full filename and path, or use Citation Finder > Upload CSV.') from exc
        try:
            result = import_citation_csv(raw, approve=opts['approve'])
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages)) from exc
        self.stdout.write(self.style.SUCCESS('Created {created}, duplicates {duplicates}, invalid {invalid}. No Google Sheets access.'.format(**result)))
