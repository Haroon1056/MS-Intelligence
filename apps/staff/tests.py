from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.clients.models import (
    Client,
    ClientNAP,
    TargetKeyword,
)

from .models import (
    StaffProfile,
    StaffAlias,
    ClientAssignment,
)

from .selectors import assigned_clients_for

from .services import resolve_staff_identity


User = get_user_model()

PASSWORD = "Staff-Test-Password!729"


class StaffManagementTests(TestCase):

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

        cls.second_worker = User.objects.create_user(

            email="second@example.test",

            password=PASSWORD,

            role="backlinker",

        )

        cls.profile = StaffProfile.objects.create(

            user=cls.worker,

            display_name="Demo Backlinker",

            status="active",

        )

        cls.business = Client.objects.create(

            name="Demo Plumbing",

            website="https://plumbing.example.test/",

            industry="Plumbing",

            state="NSW",

            city="Sydney",

            notes="Private management information",

            source_sheet_url=(

                "https://docs.google.com/"
                "spreadsheets/d/private_sheet_id/edit"

            ),

        )

        cls.other_business = Client.objects.create(

            name="Demo Electrical",

            website="https://electrical.example.test/",

            industry="Electrical",

            state="SA",

            city="Adelaide",

        )


    def assignment_payload(self, business=None):

        return {

            "client": (business or self.business).pk,

            "starts_on": timezone.localdate().isoformat(),

            "ends_on": "",

            "enabled": "on",

            "notes": "",

        }


    def make_assignment(self, **kwargs):

        values = {

            "staff": self.profile,

            "client": self.business,

            "starts_on": timezone.localdate(),

            "enabled": True,

        }

        values.update(kwargs)

        return ClientAssignment.objects.create(**values)


    # 01 — Guest protection

    def test_guest_staff_access(self):

        response = self.client.get(
            reverse("staff:list")
        )

        self.assertEqual(response.status_code, 302)

        self.assertIn(
            "/accounts/login/",
            response.url,
        )


    # 02 — Create a staff profile

    def test_create_staff_profile(self):

        self.client.force_login(self.admin)

        response = self.client.post(

            reverse("staff:create"),

            {

                "user": self.second_worker.pk,

                "display_name": "Second Backlinker",

                "job_title": "SEO Specialist",

                "status": "active",

                "joined_on": "",

                "notes": "",

            },

        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(

            StaffProfile.objects.filter(

                user=self.second_worker,

            ).exists()

        )


    # 03 — One profile per account

    def test_duplicate_staff_profile_rejected(self):

        self.client.force_login(self.admin)

        response = self.client.post(

            reverse("staff:create"),

            {

                "user": self.worker.pk,

                "display_name": "Duplicate",

                "job_title": "SEO Specialist",

                "status": "active",

            },

        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(

            StaffProfile.objects.filter(

                user=self.worker,

            ).count(),

            1,

        )


    # 04 — Read-only management permissions

    def test_management_and_auditor_read_only(self):

        for user in [self.manager, self.auditor]:

            self.client.force_login(user)

            response = self.client.get(

                reverse("staff:list")

            )

            self.assertEqual(response.status_code, 200)

            response = self.client.get(

                reverse(

                    "staff:detail",

                    args=[self.profile.pk],

                )

            )

            self.assertEqual(response.status_code, 200)

            response = self.client.get(

                reverse(

                    "staff:edit",

                    args=[self.profile.pk],

                )

            )

            self.assertEqual(response.status_code, 403)


    # 05 — Backlinkers cannot access staff directory

    def test_backlinker_staff_directory_denied(self):

        self.client.force_login(self.worker)

        response = self.client.get(

            reverse("staff:list")

        )

        self.assertEqual(response.status_code, 403)


    # 06 — Search and filter

    def test_staff_search(self):

        self.client.force_login(self.admin)

        response = self.client.get(

            reverse("staff:list"),

            {"q": "Demo Backlinker"},

        )

        self.assertEqual(

            response.context["total_staff"],

            1,

        )

        response = self.client.get(

            reverse("staff:list"),

            {"q": "Unknown Employee"},

        )

        self.assertEqual(

            response.context["total_staff"],

            0,

        )


    # 07 — Alias normalisation

    def test_alias_resolution(self):

        StaffAlias.objects.create(

            staff=self.profile,

            label="Demo Worker",

        )

        result = resolve_staff_identity(

            "  DEMO   WORKER  "

        )

        self.assertEqual(result.pk, self.profile.pk)

        self.assertIsNone(

            resolve_staff_identity("Unknown Worker")

        )

        self.assertEqual(

            resolve_staff_identity(
                self.worker.email.upper()
            ).pk,

            self.profile.pk,

        )


    # 08 — Duplicate aliases rejected

    def test_duplicate_alias_rejected(self):

        StaffAlias.objects.create(

            staff=self.profile,

            label="Demo Worker",

        )

        self.client.force_login(self.admin)

        response = self.client.post(

            reverse(

                "staff:alias_add",

                args=[self.profile.pk],

            ),

            {"label": "DEMO   WORKER"},

        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(

            self.profile.aliases.count(),

            1,

        )


    # 09 — Disable incorrect alias

    def test_alias_disable(self):

        alias = StaffAlias.objects.create(

            staff=self.profile,

            label="Demo Worker",

        )

        self.client.force_login(self.admin)

        response = self.client.post(

            reverse(

                "staff:alias_toggle",

                args=[self.profile.pk, alias.pk],

            )

        )

        self.assertEqual(response.status_code, 302)

        self.assertIsNone(

            resolve_staff_identity("Demo Worker")

        )


    # 10 — Assignment and activity integration

    def test_assignment_creates_both_activity_records(self):

        self.client.force_login(self.admin)

        response = self.client.post(

            reverse(

                "staff:assignment_add",

                args=[self.profile.pk],

            ),

            self.assignment_payload(),

        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(

            self.profile.assignments.count(),

            1,

        )

        self.assertTrue(

            self.profile.events.filter(

                action="Client assigned",

            ).exists()

        )

        self.assertTrue(

            self.business.events.filter(

                action="Client assigned",

            ).exists()

        )


    # 11 — Overlapping periods prevented

    def test_overlapping_assignment_rejected(self):

        self.make_assignment()

        self.client.force_login(self.admin)

        payload = self.assignment_payload()

        payload["starts_on"] = (

            timezone.localdate() + timedelta(days=1)

        ).isoformat()

        response = self.client.post(

            reverse(

                "staff:assignment_add",

                args=[self.profile.pk],

            ),

            payload,

        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(

            self.profile.assignments.count(),

            1,

        )


    # 12 — Invalid assignment dates

    def test_assignment_end_before_start_rejected(self):

        self.client.force_login(self.admin)

        payload = self.assignment_payload()

        payload["ends_on"] = (

            timezone.localdate() - timedelta(days=1)

        ).isoformat()

        response = self.client.post(

            reverse(

                "staff:assignment_add",

                args=[self.profile.pk],

            ),

            payload,

        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(

            self.profile.assignments.count(),

            0,

        )


    # 13 — Cross-profile assignment security

    def test_cannot_edit_another_profile_assignment(self):

        second = StaffProfile.objects.create(

            user=self.second_worker,

            display_name="Second Backlinker",

        )

        assignment = self.make_assignment(
            staff=second,
        )

        self.client.force_login(self.admin)

        response = self.client.get(

            reverse(

                "staff:assignment_edit",

                args=[self.profile.pk, assignment.pk],

            )

        )

        self.assertEqual(response.status_code, 404)


    # 14 — Restricted client information

    def test_assigned_client_restricted_information(self):

        self.make_assignment()

        TargetKeyword.objects.create(

            client=self.business,

            keyword="Allowed Target Keyword",

            target_url=self.business.website,

            is_active=True,

        )

        TargetKeyword.objects.create(

            client=self.business,

            keyword="Retired Secret Keyword",

            target_url=self.business.website,

            is_active=False,

        )

        nap = ClientNAP.objects.create(

            client=self.business,

            business_name="Approved Business Name",

            phone="+61 2 0000 0000",

            website=self.business.website,

            public_address="Example Public Address",

        )

        self.client.force_login(self.worker)

        url = reverse(

            "clients:detail",

            args=[self.business.pk],

        )

        response = self.client.get(

            url,

            {"tab": "source"},

        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(

            response,

            "Allowed Target Keyword",

        )

        self.assertNotContains(

            response,

            "Retired Secret Keyword",

        )

        self.assertNotContains(

            response,

            self.business.source_sheet_url,

        )

        self.assertNotContains(

            response,

            self.business.notes,

        )

        self.assertNotContains(

            response,

            nap.business_name,

        )

        nap.approved_at = timezone.now()

        nap.approved_by = self.admin

        nap.save()

        response = self.client.get(url)

        self.assertContains(

            response,

            "Approved Business Name",

        )

        response = self.client.get(

            reverse(

                "clients:detail",

                args=[self.other_business.pk],

            )

        )

        self.assertEqual(response.status_code, 404)


    # 15 — Expired, scheduled and revoked assignments

    def test_invalid_assignment_periods_block_access(self):

        today = timezone.localdate()

        assignment = self.make_assignment(

            starts_on=today - timedelta(days=10),

            ends_on=today - timedelta(days=1),

        )

        self.assertFalse(

            assigned_clients_for(self.worker).exists()

        )

        assignment.starts_on = today + timedelta(days=1)

        assignment.ends_on = None

        assignment.save()

        self.assertFalse(

            assigned_clients_for(self.worker).exists()

        )

        assignment.starts_on = today

        assignment.enabled = False

        assignment.save()

        self.assertFalse(

            assigned_clients_for(self.worker).exists()

        )


    # 16 — Inactive profile and account

    def test_inactive_staff_blocks_client_access(self):

        self.make_assignment()

        self.profile.status = "inactive"

        self.profile.save()

        self.assertFalse(

            assigned_clients_for(self.worker).exists()

        )

        self.profile.status = "active"

        self.profile.save()

        self.worker.is_active = False

        self.worker.save()

        self.assertFalse(

            assigned_clients_for(self.worker).exists()

        )


    # 17 — Client status integration

    def test_paused_and_archived_clients(self):

        self.make_assignment()

        self.business.status = "paused"

        self.business.save()

        self.assertTrue(

            assigned_clients_for(self.worker).exists()

        )

        self.business.status = "archived"

        self.business.save()

        self.assertFalse(

            assigned_clients_for(self.worker).exists()

        )


    # 18 — Account without staff profile

    def test_worker_without_profile_sees_empty_workspace(self):

        self.client.force_login(self.second_worker)

        response = self.client.get(

            reverse("staff:my_clients")

        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(

            response.context["client_count"],

            0,

        )


    # 19 — Assigned staff displayed on client profile

    def test_client_profile_displays_assigned_staff(self):

        self.make_assignment()

        self.client.force_login(self.admin)

        response = self.client.get(

            reverse(

                "clients:detail",

                args=[self.business.pk],

            )

        )

        self.assertContains(

            response,

            self.profile.display_name,

        )

        self.assertEqual(

            response.context["assigned_staff"].count(),

            1,

        )


    # 20 — Account role changes stop backlinker access

    def test_role_change_disables_assignment_access(self):

        self.make_assignment()

        self.worker.role = "auditor"

        self.worker.save()

        self.assertFalse(

            assigned_clients_for(self.worker).exists()

        )