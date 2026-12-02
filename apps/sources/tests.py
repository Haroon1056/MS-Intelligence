import json

from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.clients.models import (
    Client,
    MonthlyAllocation,
)

from apps.staff.models import (
    StaffProfile,
    StaffAlias,
)

from .forms import SourceConfigForm

from .google_api import (
    GoogleSheetsReader,
    SourceError,
    allowed_ranges,
)

from .models import (
    SourceConfig,
    SyncRun,
)

from .parser import (
    build_snapshot,
    parse_working_date,
    inspect_source,
)

from .selectors import (
    get_source_state,
    latest_successful_snapshot,
)

from .services import (
    begin_sync,
    finish_sync,
    sync_client,
)

from .google_api import (
    is_backlink_tab,
    tab_year,
)


User = get_user_model()

PASSWORD = "Source-Test-Password!729"


HEADERS = [

    "Staff Name",

    "Date",

    "Working Week",

    "Backlink Type",

    "Company Name",

    "Target Keyword",

    "Target URL",

    "Website URL",

    "Published Link",

    "DA",

    "PA",

    "Spam Score",

]


class FakeReader:

    def __init__(self, bad_header=False):

        self.bad_header = bad_header

        self.calls = []

    def metadata(self):

        return [

            {

                "title": "2026 Backlinks",

                "year": 2026,

                "row_count": 5,

            },

        ]

    def read_rows(
        self,
        title,
        start,
        end,
        formatted=False,
        layout="legacy",
    ):

        self.calls.append(
            (title, start, end, formatted)
        )

        if formatted:

            headers = list(HEADERS)

            if self.bad_header:

                headers[0] = "Unexpected Column"

            yield start, headers

            return

        records = {

            2: [

                "Demo Worker",

                "01/12/2026",

                "Week 1",

                "Local Citation",

                "Demo Plumbing",

                "Fictional Keyword",

                "https://example.test/",

                "https://directory.example.test/",

                "https://directory.example.test/listing",

                45,

                35,

                3,

            ],

            3: [

                "Unknown Worker",

                "",

                "",

                "Business Profile",

                "Demo Plumbing",

                "Test Keyword",

                "https://example.test/",

                "https://profile.example.test/",

                "Pending",

                "",

                "",

                "",

            ],

            4: [

                "",

                "2026-12-02",

                "",

                "Local Citation",

                "Demo Plumbing",

                "Another Keyword",

                "https://example.test/",

                "",

                "",

                "",

                "",

                "",

            ],

            5: ["December"] + [""] * 11,

        }

        for number in range(start, end + 1):

            if number in records:

                yield number, records[number]

class ShiftedFakeReader(FakeReader):

    def __init__(self):

        super().__init__()

        self.body_layouts = []

    def read_rows(
        self,
        title,
        start,
        end,
        formatted=False,
        layout="legacy",
    ):

        if formatted:

            if layout == "legacy":

                headers = (

                    list(HEADERS[1:8])

                    + [""]

                    + list(HEADERS[8:12])

                )

            else:

                headers = list(HEADERS)

            yield start, headers

            return

        self.body_layouts.append(layout)

        yield from super().read_rows(

            title,

            start,

            end,

            formatted=False,

            layout=layout,

        )

class SourceIntegrationTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.admin = User.objects.create_superuser(

            email="sourceadmin@example.test",

            password=PASSWORD,

        )

        cls.manager = User.objects.create_user(

            email="manager@example.test",

            password=PASSWORD,

            role="management",

        )

        cls.auditor = User.objects.create_user(

            email="auditor@example.test",

            password=PASSWORD,

            role="auditor",

        )

        cls.worker = User.objects.create_user(

            email="worker@example.test",

            password=PASSWORD,

            role="backlinker",

        )

        cls.business = Client.objects.create(

            name="Demo Plumbing",

            website="https://example.test/",

            industry="Plumbing",

            source_sheet_url=(

                "https://docs.google.com/"
                "spreadsheets/d/demo_sheet_123/edit"

            ),

        )

        cls.config = SourceConfig.objects.create(

            client=cls.business,

            header_row=1,

        )

        cls.profile = StaffProfile.objects.create(

            user=cls.worker,

            display_name="Demo Worker",

        )

        StaffAlias.objects.create(

            staff=cls.profile,

            label="Demo Worker",

        )

    def run_fake_sync(self):

        with patch(

            "apps.sources.services.GoogleSheetsReader",

        ) as reader_class:

            reader_class.return_value.__enter__.return_value = (
                FakeReader()
            )

            return sync_client(
                self.business.pk,
                self.admin,
            )


    # 01 — Guests cannot access source management

    def test_guest_protection(self):

        response = self.client.get(
            reverse("sources:list"),
        )

        self.assertEqual(
            response.status_code,
            302,
        )


    # 02 — Only administrators can access sources

    def test_source_role_restrictions(self):

        for user in [

            self.manager,

            self.auditor,

            self.worker,

        ]:

            self.client.force_login(user)

            for url in [

                reverse("sources:list"),

                reverse(

                    "sources:detail",

                    args=[self.business.pk],

                ),

            ]:

                response = self.client.get(url)

                self.assertEqual(
                    response.status_code,
                    403,
                )

            response = self.client.post(

                reverse(

                    "sources:sync",

                    args=[self.business.pk],

                ),

            )

            self.assertEqual(
                response.status_code,
                403,
            )


    # 03 — Source configuration saves

    def test_configure_source(self):

        self.client.force_login(self.admin)

        response = self.client.post(

            reverse(

                "sources:configure",

                args=[self.business.pk],

            ),

            {

                "enabled": "on",

                "header_row": "2",

                "header_overrides": "{}",

            },

        )

        self.assertEqual(response.status_code, 302)

        self.config.refresh_from_db()

        self.assertEqual(
            self.config.header_row,
            2,
        )


    # 04 — Invalid header overrides are rejected

    def test_invalid_override_rejected(self):

        form = SourceConfigForm(

            data={

                "enabled": "on",

                "header_row": 1,

                "header_overrides": json.dumps({

                    "NAP Citation Info": 2,

                }),

            },

            instance=self.config,

        )

        self.assertFalse(form.is_valid())


    # 05 — Refresh requires POST

    def test_sync_requires_post(self):

        self.client.force_login(self.admin)

        response = self.client.get(

            reverse(

                "sources:sync",

                args=[self.business.pk],

            ),

        )

        self.assertEqual(
            response.status_code,
            405,
        )

        self.assertEqual(
            SyncRun.objects.count(),
            0,
        )


    # 06 — Credential columns are never requested

    def test_safe_ranges(self):

        self.assertEqual(

            allowed_ranges(
                "2026 Backlinks",
                2,
                100,
            ),

            [

                "'2026 Backlinks'!B2:I100",

                "'2026 Backlinks'!M2:P100",

            ],

        )

        with self.assertRaises(SourceError):

            allowed_ranges(
                "Client Information",
                1,
                100,
            )


    # 07 — Both value blocks retain row alignment

    def test_range_alignment(self):

        reader = GoogleSheetsReader(
            "demo_sheet_123",
        )

        with patch.object(

            reader,

            "_get",

            return_value={

                "valueRanges": [

                    {"values": [["Worker"], []]},

                    {
                        "values": [
                            [],
                            ["https://example.test/live"],
                        ],
                    },

                ],

            },

        ) as request:

            rows = list(

                reader.read_rows(
                    "2026 Backlinks",
                    2,
                    3,
                )

            )

        self.assertEqual(
            rows[0][0],
            2,
        )

        self.assertEqual(
            rows[0][1][0],
            "Worker",
        )

        self.assertEqual(
            rows[0][1][8],
            "",
        )

        self.assertEqual(
            rows[1][1][8],
            "https://example.test/live",
        )

        params = request.call_args.kwargs["params"]

        ranges = [

            value

            for key, value in params

            if key == "ranges"

        ]

        self.assertEqual(

            ranges,

            [

                "'2026 Backlinks'!B2:I3",

                "'2026 Backlinks'!M2:P3",

            ],

        )


    # 08 — Invalid layout stops body reading

    def test_header_mismatch_fails_closed(self):

        reader = FakeReader(
            bad_header=True,
        )

        with self.assertRaises(SourceError):

            build_snapshot(
                reader,
                self.config,
            )

        self.assertTrue(

            all(call[3] for call in reader.calls)

        )


    # 09 — Date parsing

    def test_working_date_formats(self):

        expected = date(2026, 12, 1)

        serial = (

            expected - date(1899, 12, 30)

        ).days

        for value in [

            serial,

            "01/12/2026",

            "2026-12-01",

        ]:

            self.assertEqual(

                parse_working_date(value),

                expected,

            )

        self.assertIsNone(

            parse_working_date("invalid date")

        )


    # 10 — Accurate initial summary

    def test_snapshot_statistics(self):

        summary = build_snapshot(

            FakeReader(),

            self.config,

        )

        self.assertEqual(
            summary["records"],
            3,
        )

        self.assertEqual(
            summary["published"],
            1,
        )

        self.assertEqual(
            summary["missing_published"],
            1,
        )

        self.assertEqual(
            summary["invalid_published"],
            1,
        )

        self.assertEqual(
            summary["matched_staff"],
            1,
        )

        self.assertEqual(
            summary["unmatched_staff"],
            1,
        )

        self.assertEqual(
            summary["blank_staff"],
            1,
        )

        self.assertEqual(
            summary["undated"],
            1,
        )

        self.assertEqual(
            summary["skipped"],
            1,
        )

        self.assertEqual(
            summary["months"]["2026-12"],
            2,
        )

        self.assertEqual(

            summary["staff"][str(self.profile.pk)],

            1,

        )


    # 11 — Successful refresh and data minimisation

    def test_successful_sync_no_raw_urls_stored(self):

        run = self.run_fake_sync()

        self.assertEqual(
            run.status,
            SyncRun.Status.SUCCESS,
        )

        self.assertEqual(
            run.summary["records"],
            3,
        )

        stored = json.dumps(run.summary)

        self.assertNotIn(
            "https://",
            stored,
        )

        self.assertNotIn(
            "Fictional Keyword",
            stored,
        )

        self.assertNotIn(
            "Unknown Worker",
            stored,
        )

        self.assertEqual(

            latest_successful_snapshot(
                self.business
            ).pk,

            run.pk,

        )

        second = self.run_fake_sync()

        self.assertEqual(
            second.summary["records"],
            3,
        )


    # 12 — Failed refresh preserves successful snapshot

    def test_failure_preserves_snapshot(self):

        previous = self.run_fake_sync()

        with patch(

            "apps.sources.services.GoogleSheetsReader",

        ) as reader_class:

            reader_class.return_value.__enter__.side_effect = (
                SourceError("Connection unavailable.")
            )

            failed = sync_client(
                self.business.pk,
                self.admin,
            )

        self.assertEqual(
            failed.status,
            SyncRun.Status.FAILED,
        )

        state = get_source_state(
            self.business,
        )

        self.assertEqual(
            state["snapshot"].pk,
            previous.pk,
        )

        self.assertTrue(
            state["stale"],
        )


    # 13 — Changing URL invalidates the current snapshot

    def test_changed_source_url_invalidates_snapshot(self):

        self.run_fake_sync()

        self.business.source_sheet_url = (

            "https://docs.google.com/"
            "spreadsheets/d/new_sheet_id/edit"

        )

        self.business.save()

        self.assertIsNone(

            latest_successful_snapshot(
                self.business
            )

        )


    # 14 — Concurrent refresh protection

    def test_existing_running_sync_blocks_another(self):

        begin_sync(
            self.business.pk,
            self.admin,
        )

        with self.assertRaises(SourceError):

            begin_sync(
                self.business.pk,
                self.admin,
            )


    # 15 — Source changes during sync prevent publication

    def test_configuration_change_during_sync(self):

        run, config, spreadsheet_id = begin_sync(

            self.business.pk,

            self.admin,

        )

        self.config.header_row = 3

        self.config.save()

        result = finish_sync(

            run.pk,

            summary={"records": 99},

        )

        self.assertEqual(

            result.status,

            SyncRun.Status.FAILED,

        )

        self.assertEqual(
            result.summary,
            {},
        )


    # 16 — Disabled or archived sources cannot run

    def test_disabled_and_archived_sources(self):

        self.config.enabled = False

        self.config.save()

        with self.assertRaises(SourceError):

            begin_sync(
                self.business.pk,
            )

        self.config.enabled = True

        self.config.save()

        self.business.status = "archived"

        self.business.save()

        with self.assertRaises(SourceError):

            begin_sync(
                self.business.pk,
            )


    # 17 — Connection testing does not create a snapshot

    def test_connection_test_only(self):

        self.client.force_login(self.admin)

        with patch(

            "apps.sources.views.test_source_connection",

            return_value=[
                {"title": "2026 Backlinks"}
            ],

        ):

            response = self.client.post(

                reverse(

                    "sources:test",

                    args=[self.business.pk],

                ),

            )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.assertEqual(
            SyncRun.objects.count(),
            0,
        )


    # 18 — Existing staff and client integration

    def test_source_detail_connected_to_previous_modules(self):

        self.run_fake_sync()

        MonthlyAllocation.objects.create(

            client=self.business,

            month=date(2026, 12, 1),

            target_links=77,

        )

        self.client.force_login(self.admin)

        response = self.client.get(

            reverse(

                "sources:detail",

                args=[self.business.pk],

            ),

        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(

            response.context["monthly_summary"][0]["target"],

            77,

        )

        self.assertContains(

            response,

            reverse(

                "staff:detail",

                args=[self.profile.pk],

            ),

        )

        self.assertContains(
            response,
            "Demo Worker",
        )

        response = self.client.get(

            reverse(

                "clients:detail",

                args=[self.business.pk],

            ),

            {"tab": "source"},

        )

        self.assertContains(

            response,

            reverse(

                "sources:detail",

                args=[self.business.pk],

            ),

        )

        # 19 — Shifted column ranges

    def test_shifted_safe_ranges(self):

        self.assertEqual(

            allowed_ranges(

                "2026 Backlinks",

                2,

                100,

                layout="shifted",

            ),

            [

                "'2026 Backlinks'!A2:H100",

                "'2026 Backlinks'!M2:P100",

            ],

        )


    # 20 — Automatic shifted layout detection

    def test_shifted_layout_snapshot(self):

        reader = ShiftedFakeReader()

        summary = build_snapshot(

            reader,

            self.config,

        )

        self.assertEqual(

            summary["records"],

            3,

        )

        self.assertEqual(

            summary["published"],

            1,

        )

        self.assertEqual(

            summary["matched_staff"],

            1,

        )

        self.assertEqual(

            summary["tabs"][0]["layout"],

            "shifted",

        )

        self.assertTrue(reader.body_layouts)

        self.assertTrue(

            all(

                layout == "shifted"

                for layout in reader.body_layouts

            )

        )

    def test_flexible_worksheet_names(self):
        for name in (
            "2026 Backlinks",
            "Backlinks 2027",
            "Backlink Tracker",
            "Backlinks",
            "December 2026 Backlinks",
            "Link Building 2026",
            "Backlinking 2026",
        ):
            self.assertTrue(
                is_backlink_tab(name),
                msg=name,
            )

        for name in (
            "NAP Citation Info",
            "Client Information",
            "Local Citations",
            "Backlink Key",
            "Sheet1",
        ):
            self.assertFalse(
                is_backlink_tab(name),
                msg=name,
            )

        self.assertEqual(
            tab_year("December 2026 Backlinks"),
            2026,
        )

        self.assertIsNone(
            tab_year("Backlinks")
        )

    def test_explicit_custom_worksheet(self):
        ranges = allowed_ranges(
            "SEO Work History",
            2,
            100,
            layout="shifted",
            approved_titles=("SEO Work History",),
        )

        self.assertEqual(
            ranges,
            [
                "'SEO Work History'!A2:H100",
                "'SEO Work History'!M2:P100",
            ],
        )

        with self.assertRaises(SourceError):
            allowed_ranges(
                "SEO Work History",
                2,
                100,
            )

        with self.assertRaises(SourceError):
            allowed_ranges(
                "Local Citations",
                2,
                100,
                approved_titles=("Local Citations",),
            )

    def test_explicit_worksheet_metadata(self):
        reader = GoogleSheetsReader(
            "demo_sheet_123",
            worksheet_names=("SEO Work History",),
        )

        with patch.object(
            reader,
            "_get",
            return_value={
                "sheets": [
                    {
                        "properties": {
                            "title": "SEO Work History",
                            "sheetType": "GRID",
                            "gridProperties": {
                                "rowCount": 100,
                                "columnCount": 20,
                            },
                        },
                    },
                    {
                        "properties": {
                            "title": "2026 Backlinks",
                            "sheetType": "GRID",
                            "gridProperties": {
                                "rowCount": 100,
                                "columnCount": 20,
                            },
                        },
                    },
                ],
            },
        ):
            tabs = reader.metadata()

        self.assertEqual(len(tabs), 1)

        self.assertEqual(
            tabs[0]["title"],
            "SEO Work History",
        )

        self.assertIsNone(tabs[0]["year"])

    def test_snapshot_contains_advanced_analytics(self):
        summary = build_snapshot(
            FakeReader(),
            self.config,
        )

        self.assertEqual(
            summary["records"],
            3,
        )

        analytics = summary["analytics"]

        self.assertEqual(
            analytics["version"],
            1,
        )

        self.assertEqual(
            sum(
                cell["counts"].get("records", 0)
                for cell in analytics["cells"]
            ),
            3,
        )

        stored = json.dumps(analytics)

        self.assertNotIn("https://", stored)
        self.assertNotIn("Fictional Keyword", stored)