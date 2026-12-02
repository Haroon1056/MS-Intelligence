from datetime import date

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.clients.models import Client
from apps.sources.models import SourceConfig, SyncRun
from apps.sources.selectors import source_signature

from .engine import (
    AnalyticsAccumulator,
    classify_type,
    canonical_url,
    referring_domain,
    parse_score,
)

from .selectors import aggregate_analytics

User = get_user_model()

def sample_record(**changes):
    record = {
        "staff": "Demo Backlinker",
        "date": "01/12/2026",
        "week": "Week 1",
        "link_type": "Local Citation",
        "company": "Demo Business",
        "keyword": "Demo Keyword",
        "target_url": "https://example.com/",
        "website_url": "https://directory.example.com.au/",
        "published_url": (
            "https://directory.example.com.au/listing"
        ),
        "da": 45,
        "pa": 35,
        "spam_score": "3%",
    }

    record.update(changes)

    return record

def make_source(engine):
    return [{
        "client_id": 1,
        "client_name": "Demo Business",
        "analytics": engine.export(),
    }]

class BacklinkEngineTests(SimpleTestCase):

    def test_backlink_type_classification(self):
        self.assertEqual(
            classify_type("Guesst Post"),
            "Guest Post",
        )

        self.assertEqual(
            classify_type("SBM"),
            "Social Bookmarking",
        )

        self.assertEqual(
            classify_type("Business Listing"),
            "Local Citation",
        )

        self.assertEqual(
            classify_type("Unrecognised"),
            "Other / Unclassified",
        )

    def test_url_normalisation(self):
        self.assertEqual(
            canonical_url(
                "https://EXAMPLE.COM:443/page#section"
            ),
            "https://example.com/page",
        )

        self.assertIsNone(
            canonical_url("Pending")
        )

        self.assertIsNone(
            canonical_url(
                "https://user:password@example.com/"
            )
        )

    def test_domain_extraction(self):
        self.assertEqual(
            referring_domain(
                "https://directory.example.com.au/listing"
            ),
            "example.com.au",
        )

        self.assertEqual(
            referring_domain(
                "https://sub.example.co.uk/page"
            ),
            "example.co.uk",
        )

    def test_authority_score_validation(self):
        self.assertEqual(
            parse_score(45),
            (45.0, None),
        )

        self.assertEqual(
            parse_score("3%", spam=True),
            (3.0, None),
        )

        self.assertEqual(
            parse_score(0.03, spam=True),
            (None, "ambiguous"),
        )

        self.assertEqual(
            parse_score(120),
            (None, "invalid"),
        )

    def test_duplicate_screening(self):
        engine = AnalyticsAccumulator()

        engine.add(
            sample_record(),
            staff_id=1,
            working_date=date(2026, 12, 1),
        )

        engine.add(
            sample_record(
                published_url=(
                    "https://directory.example.com.au/"
                    "listing#section"
                ),
            ),
            staff_id=2,
            working_date=date(2026, 12, 2),
        )

        stats = aggregate_analytics(
            make_source(engine)
        )

        self.assertEqual(stats["records"], 2)
        self.assertEqual(stats["published"], 2)
        self.assertEqual(stats["unique_published"], 1)
        self.assertEqual(stats["duplicates"], 1)
        self.assertEqual(stats["au_links"], 1)

    def test_combined_filters(self):
        engine = AnalyticsAccumulator()

        engine.add(
            sample_record(da=40),
            staff_id=1,
            working_date=date(2026, 12, 1),
        )

        engine.add(
            sample_record(
                published_url=(
                    "https://example.org/second"
                ),
                link_type="Guest Post",
                da=80,
            ),
            staff_id=2,
            working_date=date(2026, 11, 1),
        )

        sources = make_source(engine)

        total = aggregate_analytics(sources)

        self.assertEqual(
            total["averages"]["da"],
            60.0,
        )

        result = aggregate_analytics(
            sources,
            month="2026-12",
            staff="1",
            category="Local Citation",
        )

        self.assertEqual(result["records"], 1)
        self.assertEqual(result["unique_published"], 1)
        self.assertEqual(result["averages"]["da"], 40.0)

    def test_historical_domain_limit(self):
        engine = AnalyticsAccumulator()

        for number in range(11):
            engine.add(
                sample_record(
                    published_url=(
                        "https://directory.example.com.au/"
                        f"listing-{number}"
                    ),
                ),
                staff_id=1,
                working_date=date(2026, 12, 1),
            )

        result = aggregate_analytics(
            make_source(engine),
            month="2026-12",
        )

        self.assertEqual(
            result["unique_published"],
            11,
        )

        self.assertEqual(
            result["unique_domains"],
            1,
        )

        warnings = result["domain_limit_warnings"]

        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["excess"], 1)

class BacklinkDashboardTests(TestCase):

    def test_permissions_and_existing_source_integration(self):
        manager = User.objects.create_user(
            email="analytics-manager@example.test",
            password="Test-Password!729",
            role="management",
        )

        backlinker = User.objects.create_user(
            email="analytics-worker@example.test",
            password="Test-Password!729",
            role="backlinker",
        )

        business = Client.objects.create(
            name="Analytics Demo Client",
            website="https://example.com/",
            industry="Construction",
            source_sheet_url=(
                "https://docs.google.com/"
                "spreadsheets/d/demo_analytics/edit"
            ),
        )

        config = SourceConfig.objects.create(
            client=business,
        )

        engine = AnalyticsAccumulator()

        engine.add(
            sample_record(),
            working_date=date(2026, 12, 1),
        )

        SyncRun.objects.create(
            client=business,
            source_signature=source_signature(
                business,
                config,
            ),
            status=SyncRun.Status.SUCCESS,
            finished_at=timezone.now(),
            summary={
                "analytics": engine.export(),
            },
        )

        url = reverse("backlinks:index")

        self.assertEqual(
            self.client.get(url).status_code,
            302,
        )

        self.client.force_login(backlinker)

        self.assertEqual(
            self.client.get(url).status_code,
            403,
        )

        self.client.force_login(manager)

        response = self.client.get(
            url,
            {
                "client": str(business.pk),
                "month": "2026-12",
            },
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.context["stats"]["records"],
            1,
        )

        self.assertEqual(
            response.context["source_count"],
            1,
        )

        self.assertNotContains(
            response,
            business.source_sheet_url,
        )