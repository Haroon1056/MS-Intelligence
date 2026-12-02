"""Local citation-library import only; no external network or Sheets calls."""
import csv
import io
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from .models import CitationSite

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10000

@transaction.atomic
def import_citation_csv(raw, *, approve=False):
    if not raw or len(raw) > MAX_BYTES:
        raise ValidationError('Choose a non-empty CSV file of up to 5 MB.')
    try:
        content = raw.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValidationError('Save the file as CSV UTF-8 and try again.') from exc
    if '\x00' in content:
        raise ValidationError('Choose a plain CSV text file, not an Excel workbook.')
    result = {'created': 0, 'duplicates': 0, 'invalid': 0}
    try:
        reader = csv.DictReader(io.StringIO(content, newline=''), strict=True)
        headers = reader.fieldnames or []
        normalized = [h.strip().lower() for h in headers]
        if len(normalized) != len(set(normalized)) or not {'site name', 'site url'}.issubset(normalized):
            raise ValidationError('Required CSV headings: Site Name and Site URL. Use unique column headings.')
        reader.fieldnames = normalized
        for number, row in enumerate(reader, start=1):
            if number > MAX_ROWS:
                raise ValidationError('Maximum 10,000 rows per import. No records were saved.')
            if None in row:
                result['invalid'] += 1
                continue
            def field(key, default=''):
                return (row.get(key) or '').strip() or default
            name, url = field('site name'), field('site url')
            if not name and not url and not any(row.values()):
                continue
            if not name or not url:
                result['invalid'] += 1
                continue
            if CitationSite.objects.filter(site_url=url).exists():
                result['duplicates'] += 1
                continue
            cost = field('cost').lower()
            quality = field('quality').lower()
            site = CitationSite(name=name, site_url=url, submission_url=field('submission url'),
                industry=field('industry fit', 'General'), location=field('location fit', 'Australia'),
                cost=cost if cost in ('free', 'paid') else 'unknown',
                quality=quality if quality in ('high', 'medium') else 'unrated', approved=approve)
            try:
                site.full_clean()
                with transaction.atomic():
                    site.save(force_insert=True)
            except ValidationError:
                result['invalid'] += 1
            except IntegrityError:
                if CitationSite.objects.filter(site_url=url).exists():
                    result['duplicates'] += 1
                else:
                    raise
            else:
                result['created'] += 1
    except csv.Error as exc:
        raise ValidationError('Malformed CSV. No records were saved.') from exc
    return result
