from django.test import TestCase, Client

from django.urls import reverse

from django.contrib.auth import get_user_model

from django.db import IntegrityError, transaction

User = get_user_model()

PASSWORD = "Test-Account-Password!729"

class AccountsTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.root = User.objects.create_superuser(
            email="root@example.test",
            password=PASSWORD,
        )

        cls.admin = User.objects.create_user(
            email="admin@example.test",
            password=PASSWORD,
            role="admin",
        )

        cls.worker = User.objects.create_user(
            email="worker@example.test",
            password=PASSWORD,
            role="backlinker",
        )

        cls.auditor = User.objects.create_user(
            email="audit@example.test",
            password=PASSWORD,
            role="auditor",
        )

    def test_guest_dashboard_redirect(self):

        response = self.client.get(
            reverse("core:dashboard")
        )

        self.assertRedirects(
            response,
            reverse("accounts:login") + "?next=/dashboard/",
        )

    def test_email_login_case_insensitive(self):

        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": "WORKER@example.test",
                "password": PASSWORD,
            },
        )

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
        )

        self.assertEqual(
            int(self.client.session["_auth_user_id"]),
            self.worker.pk,
        )

    def test_wrong_password(self):

        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.worker.email,
                "password": "incorrect-password",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )

    def test_inactive_login(self):

        self.worker.is_active = False
        self.worker.save()

        result = self.client.login(
            email=self.worker.email,
            password=PASSWORD,
        )

        self.assertFalse(result)

    def test_remember_me(self):

        self.client.post(
            reverse("accounts:login"),
            {
                "username": self.worker.email,
                "password": PASSWORD,
                "remember_me": "on",
            },
        )

        self.assertFalse(
            self.client.session.get_expire_at_browser_close()
        )

    def test_default_session(self):

        self.client.post(
            reverse("accounts:login"),
            {
                "username": self.worker.email,
                "password": PASSWORD,
            },
        )

        self.assertTrue(
            self.client.session.get_expire_at_browser_close()
        )

    def test_logout_post_only(self):

        self.client.force_login(self.worker)

        response = self.client.get(
            reverse("accounts:logout")
        )

        self.assertEqual(response.status_code, 405)

        response = self.client.post(
            reverse("accounts:logout")
        )

        self.assertRedirects(
            response,
            reverse("accounts:login"),
        )

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )

    def test_logout_csrf(self):

        client = Client(enforce_csrf_checks=True)

        client.force_login(self.worker)

        response = client.post(
            reverse("accounts:logout")
        )

        self.assertEqual(response.status_code, 403)

    def test_worker_cannot_manage_users(self):

        self.client.force_login(self.worker)

        protected_urls = [
            reverse("accounts:users"),
            reverse("accounts:user_create"),
            reverse(
                "accounts:user_edit",
                args=[self.auditor.pk],
            ),
        ]

        for url in protected_urls:

            response = self.client.get(url)

            self.assertEqual(
                response.status_code,
                403,
            )

    def test_admin_cannot_edit_protected_users(self):

        self.client.force_login(self.admin)

        for account in [self.root, self.admin]:

            response = self.client.get(
                reverse(
                    "accounts:user_edit",
                    args=[account.pk],
                )
            )

            self.assertEqual(
                response.status_code,
                404,
            )

    def test_admin_create_worker(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("accounts:user_create"),
            {
                "email": "new@example.test",
                "first_name": "New",
                "last_name": "Worker",
                "role": "backlinker",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )

        self.assertRedirects(
            response,
            reverse("accounts:users"),
        )

        user = User.objects.get(
            email="new@example.test"
        )

        self.assertTrue(
            user.check_password(PASSWORD)
        )

        self.assertFalse(user.is_staff)

    def test_admin_cannot_promote(self):

        self.client.force_login(self.admin)

        response = self.client.post(
            reverse(
                "accounts:user_edit",
                args=[self.worker.pk],
            ),
            {
                "first_name": "Worker",
                "last_name": "Test",
                "role": "admin",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.worker.refresh_from_db()

        self.assertEqual(
            self.worker.role,
            "backlinker",
        )

    def test_profile_cannot_change_role(self):

        self.client.force_login(self.worker)

        self.client.post(
            reverse("accounts:profile"),
            {
                "first_name": "Test",
                "last_name": "User",
                "role": "admin",
                "is_superuser": "on",
            },
        )

        self.worker.refresh_from_db()

        self.assertEqual(
            self.worker.first_name,
            "Test",
        )

        self.assertEqual(
            self.worker.role,
            "backlinker",
        )

        self.assertFalse(
            self.worker.is_superuser
        )

    def test_case_insensitive_duplicate_email(self):

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                User.objects.create_user(
                    email="WORKER@example.test",
                    password=PASSWORD,
                )

    def test_password_change(self):

        self.client.force_login(self.worker)

        new_password = "Different-Account-Password!934"

        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": PASSWORD,
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )

        self.assertRedirects(
            response,
            reverse("accounts:profile"),
        )

        self.worker.refresh_from_db()

        self.assertTrue(
            self.worker.check_password(new_password)
        )

        self.assertIn(
            "_auth_user_id",
            self.client.session,
        )

    def test_external_redirect_not_allowed(self):

        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.worker.email,
                "password": PASSWORD,
                "next": "https://example.com/",
            },
        )

        self.assertRedirects(
            response,
            reverse("core:dashboard"),
        )