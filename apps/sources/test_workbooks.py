from unittest.mock import Mock, patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.clients.models import Client
from .models import SourceConfig
from .google_api import SourceError
from .workbooks import attach_workbooks, worksheet_preview


class WorkbookTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(email="qa@example.test", role="admin")
        self.client.force_login(self.admin)

    def test_repeat_registration_and_headers(self):
        url = reverse("sources:attach_tracking")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(Client.objects.count(), 6)
        self.assertEqual(SourceConfig.objects.count(), 6)
        self.assertEqual(SourceConfig.objects.get(client__name__startswith="Bezt").header_row, 6)

    def test_conflict_rolls_back_other_clients(self):
        Client.objects.create(name="Spacetel", source_sheet_url="https://docs.google.com/spreadsheets/d/other/edit")
        with self.assertRaises(SourceError):
            attach_workbooks(self.admin)
        self.assertEqual(Client.objects.count(), 1)

    def test_worksheet_directory_and_worker_restriction(self):
        attach_workbooks(self.admin)
        client = Client.objects.first()
        url = reverse("sources:worksheets", args=[client.pk])
        with patch("apps.sources.google_api.GoogleSheetsReader") as reader:
            api = reader.return_value.__enter__.return_value
            api.spreadsheet_id = "test"
            api._get.return_value = {"sheets": [{"properties": {"title": "Extra worksheet", "sheetId": 42}}]}
            response = self.client.get(url, {"tab": "42"})
            self.assertContains(response, "Extra worksheet")
            self.assertContains(response, "edit#gid=42")
            self.admin.role = "backlinker"
            self.admin.save()
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_citation_preview_reads_only_reporting_columns(self):
        reader = Mock()
        reader._get.side_effect = [
            {"valueRanges": [{"values": [["No.", "Directory Link", "DA", "Quality", "Link type"]]},
                             {"values": [["Published Link", "Correct NAP Submitted", "Completed"]]}]},
            {"valueRanges": [{"values": [[1, "Directory"]]}, {"values": [["Recorded"]]}]},
        ]
        headers, rows = worksheet_preview(reader, {"title": "Local Citations"})
        self.assertEqual(len(headers), 8)
        self.assertEqual(rows[0][5], "Recorded")
        ranges = [v.split("!")[1] for call in reader._get.call_args_list for k, v in call.kwargs["params"] if k=="ranges"]
        self.assertEqual(ranges, ["A7:E7", "I7:K7", "A8:E", "I8:K"])
