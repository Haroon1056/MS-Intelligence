from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import (
    Client,
    ClientNAP,
    TargetKeyword,
    MonthlyAllocation,
)
from .services import calculate_campaign_plan

User = get_user_model()

PASSWORD = "Client-Test-Password!729"

class ClientManagementTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.admin = User.objects.create_superuser(
            email="admin@example.test",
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
            country="Australia",
            state="NSW",
            city="Sydney",
            standard_monthly_allocation=77,
            source_sheet_url=(
                "https://docs.google.com/"
                "spreadsheets/d/demo_sheet_123/edit"
            ),
            created_by=cls.admin,
        )

        cls.other_business = Client.objects.create(
            name="Demo Electrical",
            website="https://electrical.example.test/",
            industry="Electrical",
            state="SA",
            city="Adelaide",
        )

    def client_payload(self, name="New Test Client"):

        return {
            "name": name,
            "website": "https://new.example.test/",
            "industry": "Construction",
            "country": "Australia",
            "state": "NSW",
            "city": "Sydney",
            "status": "active",
            "campaign_start": "2027-01-01",
            "standard_monthly_allocation": "56",
            "source_sheet_url": "",
            "notes": "",
        }

    def nap_payload(self):

        return {
            "business_name": "Demo Plumbing",
            "address_visibility": "public",
            "public_address": "Example business address",
            "service_area": "Sydney",
            "phone": "+61 2 0000 0000",
            "website": "https://example.test/",
            "business_email": "",
        }

    # 01 — Guest protection

    def test_guest_cannot_view_clients(self):

        response = self.client.get(
            reverse("clients:list")
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.assertIn(
            "/accounts/login/",
            response.url,
        )

    # 02 — Administrator access

    def test_admin_can_view_client_list(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("clients:list")
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertContains(
            response,
            self.business.name,
        )

    # 03 — Management and auditor access

    def test_read_only_roles_can_view(self):

        for user in [self.manager, self.auditor]:

            self.client.force_login(user)

            response = self.client.get(
                reverse(
                    "clients:detail",
                    args=[self.business.pk],
                )
            )

            self.assertEqual(
                response.status_code,
                200,
            )

            response = self.client.post(
                reverse("clients:create"),
                self.client_payload(),
            )

            self.assertEqual(
                response.status_code,
                403,
            )

    # 04 — Backlinker access restriction

    def test_backlinker_client_access_requires_assignment(self):

        self.client.force_login(self.worker)

        response = self.client.get(
            reverse("clients:list")
        )

        self.assertRedirects(
            response,
            reverse("staff:my_clients"),
        )

        response = self.client.get(

            reverse(

                "clients:detail",

                args=[self.business.pk],

            )

        )

        self.assertEqual(
            response.status_code,
            404,
        )

    # 05 — Client creation

    def test_admin_can_create_client(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("clients:create"),
            self.client_payload(),
        )

        record = Client.objects.get(
            name="New Test Client",
        )

        self.assertRedirects(
            response,
            reverse(
                "clients:detail",
                args=[record.pk],
            ),
        )

        self.assertTrue(
            record.events.filter(
                action="Client created",
            ).exists()
        )

    # 06 — Duplicate client names

    def test_duplicate_client_name_rejected(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("clients:create"),
            self.client_payload("DEMO PLUMBING"),
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            Client.objects.filter(
                name__iexact="Demo Plumbing",
            ).count(),
            1,
        )

    # 07 — Search filtering

    def test_search_clients(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("clients:list"),
            {"q": "Plumbing"},
        )

        self.assertEqual(
            response.context["total_clients"],
            1,
        )

        self.assertContains(
            response,
            "Demo Plumbing",
        )

        self.assertNotContains(
            response,
            "Demo Electrical",
        )

    # 08 — State filtering

    def test_state_filter(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("clients:list"),
            {"state": "SA"},
        )

        self.assertEqual(
            response.context["total_clients"],
            1,
        )

        self.assertContains(
            response,
            "Demo Electrical",
        )

    # 09 — Invalid Google Sheet URL

    def test_invalid_source_url_rejected(self):

        self.client.force_login(self.admin)

        payload = self.client_payload()

        payload["source_sheet_url"] = (
            "https://example.test/spreadsheets/d/123/edit"
        )

        response = self.client.post(
            reverse("clients:create"),
            payload,
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertFalse(
            Client.objects.filter(
                name="New Test Client",
            ).exists()
        )

    # 10 — Source confidentiality

    def test_manager_cannot_view_source_url(self):

        self.client.force_login(self.manager)

        response = self.client.get(
            reverse(
                "clients:detail",
                args=[self.business.pk],
            ),
            {"tab": "source"},
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertNotContains(
            response,
            self.business.source_sheet_url,
        )

    # 11 — Archive and restore

    def test_archive_and_restore(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            reverse(
                "clients:archive",
                args=[self.business.pk],
            )
        )

        self.assertRedirects(
            response,
            reverse("clients:list"),
        )

        self.business.refresh_from_db()

        self.assertEqual(
            self.business.status,
            "archived",
        )

        response = self.client.post(
            reverse(
                "clients:restore",
                args=[self.business.pk],
            )
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.business.refresh_from_db()

        self.assertEqual(
            self.business.status,
            "paused",
        )

    # 12 — Archived client protection

    def test_archived_client_cannot_be_edited(self):

        self.business.status = "archived"

        self.business.save()

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse(
                "clients:edit",
                args=[self.business.pk],
            )
        )

        self.assertEqual(
            response.status_code,
            404,
        )

    # 13 — NAP approval and invalidation

    def test_nap_approval_reset_after_edit(self):

        self.client.force_login(self.admin)

        url = reverse(
            "clients:nap_edit",
            args=[self.business.pk],
        )

        self.client.post(
            url,
            self.nap_payload(),
        )

        nap = ClientNAP.objects.get(
            client=self.business,
        )

        self.assertFalse(nap.is_approved)

        self.client.post(
            reverse(
                "clients:nap_approve",
                args=[self.business.pk],
            )
        )

        nap.refresh_from_db()

        self.assertTrue(nap.is_approved)

        payload = self.nap_payload()

        payload["phone"] = "+61 2 0000 0001"

        self.client.post(url, payload)

        nap.refresh_from_db()

        self.assertFalse(nap.is_approved)

        self.assertIsNone(nap.approved_by)

    # 14 — Incomplete NAP cannot be approved

    def test_incomplete_nap_cannot_be_approved(self):

        self.client.force_login(self.admin)

        nap = ClientNAP.objects.create(
            client=self.business,
            business_name="Demo Plumbing",
        )

        self.client.post(
            reverse(
                "clients:nap_approve",
                args=[self.business.pk],
            )
        )

        nap.refresh_from_db()

        self.assertFalse(
            nap.is_approved,
        )

    # 15 — Duplicate keyword protection

    def test_duplicate_keyword_pair_rejected(self):

        self.client.force_login(self.admin)

        url = reverse(
            "clients:keyword_add",
            args=[self.business.pk],
        )

        self.client.post(
            url,
            {
                "keyword": "Plumber Greenwich",
                "target_url": "https://example.test/",
                "is_active": "on",
            },
        )

        response = self.client.post(
            url,
            {
                "keyword": "PLUMBER GREENWICH",
                "target_url": "https://example.test/",
                "is_active": "on",
            },
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            self.business.targets.count(),
            1,
        )

    # 16 — Cross-client record protection

    def test_cannot_edit_other_client_keyword(self):

        self.client.force_login(self.admin)

        keyword = TargetKeyword.objects.create(
            client=self.other_business,
            keyword="Electrician Adelaide",
            target_url="https://electrical.example.test/",
        )

        response = self.client.get(
            reverse(
                "clients:keyword_edit",
                args=[
                    self.business.pk,
                    keyword.pk,
                ],
            )
        )

        self.assertEqual(
            response.status_code,
            404,
        )

    # 17 — Monthly allocation creation

    def test_create_monthly_allocation(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            reverse(
                "clients:allocation_add",
                args=[self.business.pk],
            ),
            {
                "month": "2027-01",
                "target_links": "77",
                "notes": "Test allocation",
            },
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        allocation = MonthlyAllocation.objects.get(
            client=self.business,
            month=date(2027, 1, 1),
        )

        self.assertEqual(
            allocation.target_links,
            77,
        )

    # 18 — Correct odd-number campaign plan

    def test_campaign_plan_calculation(self):

        plan = calculate_campaign_plan(
            date(2026, 12, 1),
            77,
        )

        self.assertEqual(
            [item["target_links"] for item in plan],
            [154, 38, 39, 77],
        )

        self.assertEqual(
            plan[1]["month"],
            date(2027, 1, 1),
        )

    # 19 — Complete campaign plan

    def test_campaign_plan_creation(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            reverse(
                "clients:campaign_plan",
                args=[self.business.pk],
            ),
            {
                "start_month": "2027-01",
                "standard_links": "77",
            },
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        targets = list(
            self.business.allocations
            .order_by("month")
            .values_list("target_links", flat=True)
        )

        self.assertEqual(
            targets,
            [154, 38, 39, 77],
        )

    # 20 — No existing allocation overwritten

    def test_campaign_plan_conflict_preserves_existing(self):

        self.client.force_login(self.admin)

        MonthlyAllocation.objects.create(
            client=self.business,
            month=date(2027, 2, 1),
            target_links=99,
        )

        response = self.client.post(
            reverse(
                "clients:campaign_plan",
                args=[self.business.pk],
            ),
            {
                "start_month": "2027-01",
                "standard_links": "77",
            },
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            self.business.allocations.count(),
            1,
        )

        self.assertEqual(
            self.business.allocations.first().target_links,
            99,
        )

    # 21 — Dashboard allocation calculation

    def test_monthly_allocation_summary(self):

        self.client.force_login(self.admin)

        MonthlyAllocation.objects.create(
            client=self.business,
            month=date(2027, 1, 1),
            target_links=77,
        )

        MonthlyAllocation.objects.create(
            client=self.other_business,
            month=date(2027, 1, 1),
            target_links=56,
        )

        response = self.client.get(
            reverse("clients:list"),
            {"month": "2027-01"},
        )

        self.assertEqual(
            response.context["total_allocation"],
            133,
        )

        self.assertEqual(
            response.context["allocated_clients"],
            2,
        )

    # 22 — Archive requires a POST

    def test_archive_get_does_not_change_status(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse(
                "clients:archive",
                args=[self.business.pk],
            )
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.business.refresh_from_db()

        self.assertEqual(
            self.business.status,
            "active",
        )