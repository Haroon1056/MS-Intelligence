"""Read-only workbook attachments for the Marketing Sweet tracking template."""
from django.db import transaction
from apps.clients.models import Client
from .google_api import SourceError, spreadsheet_id_from_url
from .models import SourceConfig

# Client name, verified website host, spreadsheet ID, backlink header row.
CLIENT_WORKBOOKS = (
    ("Jaguar Plumbing", "jaguarplumbing.com.au", "12JSt2kd2OR8eHT1H_0yRl4MA5z7BmEJ7FK3R1X1_1PM", 8),
    ("Spacetel", "spacetel.com.au", "1Dpngba-EhRJbY7X5_l_7OyUQ22MCdB3vyXh0U0sqzVA", 8),
    ("G1 Construction", "g1construction.com.au", "1Id1JckkKzmqr8EzxQTD7obf1znsYtUCVP2VqmzK9kp0", 8),
    ("Bezt Building and Pest Inspections", "beztbuildingandpestinspections.com.au", "1TKE_1ht5xq03ZEZ0AYxL8gJukTJemR373r8fa-CDfD8", 6),
    ("Excelled Electrical", "excelledelectrical.com.au", "1cBt2w01Zj2-0a7R9Y5nxOuyZGWPVj8XB-aL0YZ7gicM", 8),
    ("New Dawn Housing", "www.newdawnhousing.com", "1Z1fSpV39KpaVmLfaO2_a7N2qXUHKnI-0fis1e9vetLY", 8),
)


@transaction.atomic
def attach_workbooks(actor):
    for name, host, sheet_id, header in CLIENT_WORKBOOKS:
        url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
        linked = list(Client.objects.select_for_update().filter(source_sheet_url__contains=f"/d/{sheet_id}"))
        named = Client.objects.select_for_update().filter(name__iexact=name).first()
        if len(linked) > 1 or (linked and named and linked[0] != named):
            raise SourceError(f"{name}: resolve the duplicate client mapping before attaching.")
        client = linked[0] if linked else named
        if client is None:
            client = Client.objects.create(name=name, website=f"https://{host}/", source_sheet_url=url, created_by=actor)
        elif client.source_sheet_url:
            if spreadsheet_id_from_url(client.source_sheet_url) != sheet_id:
                raise SourceError(f"{name}: an existing source points to a different workbook.")
        else:
            client.source_sheet_url = url
            client.save(update_fields=["source_sheet_url", "updated_at"])
        config, _ = SourceConfig.objects.get_or_create(client=client, defaults={"header_row": header})
        overrides = dict(config.header_overrides or {})
        if overrides.get("2026 Backlinks", config.header_row) != header:
            overrides["2026 Backlinks"] = header
            config.header_overrides = overrides
            config.save(update_fields=["header_overrides", "updated_at"])


def workbook_tabs(reader):
    response = reader._get(params={"fields": "sheets(properties(sheetId,title,gridProperties(rowCount)))"})
    return [
        {"id": p["sheetId"], "title": p["title"], "rows": p.get("gridProperties", {}).get("rowCount", 0),
         "url": f"https://docs.google.com/spreadsheets/d/{reader.spreadsheet_id}/edit#gid={p['sheetId']}"}
        for sheet in response["sheets"] for p in [sheet["properties"]]
    ]


def cells(reader, title, ranges):
    quoted = "'" + title.replace("'", "''") + "'!"
    response = reader._get("/values:batchGet", params=[
        *(("ranges", quoted + r) for r in ranges), ("valueRenderOption", "FORMATTED_VALUE")
    ])
    blocks = response.get("valueRanges", [])
    if len(blocks) != len(ranges):
        raise SourceError("Incomplete worksheet response. Please refresh.")
    return [b.get("values", []) for b in blocks]


# Only these reviewed ranges can be read into the application preview.
# Citation account credentials in F:H stay exclusively in Google Sheets.
def worksheet_preview(reader, tab):
    title = tab["title"]
    if title == "Local Citations":
        left, right = cells(reader, title, ["A7:E7", "I7:K7"])
        headers = (left or [[]])[0] + (right or [[]])[0]
        expected = ["No.", "Directory Link", "DA", "Quality", "Link type", "Published Link", "Correct NAP Submitted", "Completed"]
        if [str(s).strip().casefold() for s in headers] != [s.casefold() for s in expected]:
            return [], []
        left, right = cells(reader, title, ["A8:E", "I8:K"])
        from itertools import zip_longest
        rows = []
        for a, b in zip_longest(left, right, fillvalue=[]):
            if any(a[1:]) or any(v for v in b if str(v).lower() != "false"):
                rows.append((a + [""] * 5)[:5] + (b + [""] * 3)[:3])
        return headers, rows
    if title == "Backlink Key":
        values, = cells(reader, title, ["B4:C"])
        if values and [str(v).strip().lower() for v in values[0]] == ["#", "type of link"]:
            return values[0], [r for r in values[1:] if any(r)]
    if title == "Client Information":
        headers, = cells(reader, title, ["B17:G17"])
        if headers and [str(v).strip().lower() for v in headers[0][:3]] == ["keyword no.", "keyword", "link url"]:
            data, = cells(reader, title, ["B18:G"])
            rows = []
            for row in data:
                if row and row[0] and not str(row[0]).strip().isdigit():
                    break
                if len(row) > 1 and str(row[0]).strip().isdigit():
                    rows.append(row)
            return headers[0], rows
    if title in ("NAP Citation Info", "NAP Citations Info"):
        fields, = cells(reader, title, ["A1:A"])
        allowed = {"business name", "client name", "website link", "google business profile link", "nap details",
                   "business website url", "short description", "long description", "contact person name & role",
                   "email address", "logo url", "keywords being targeted", "working hours"}
        selected = [(i, r[0]) for i, r in enumerate(fields, 1) if r and str(r[0]).strip().rstrip(":").lower() in allowed]
        rows = []
        for start in range(0, len(selected), 50):
            batch = selected[start:start+50]
            values = cells(reader, title, [f"B{i}" for i, _ in batch])
            rows.extend([label, v[0][0] if v and v[0] else ""] for (_, label), v in zip(batch, values))
        return ["Field", "Worksheet value"], rows
    return [], []
