from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from io import StringIO

@override_settings(AUTH_PASSWORD_VALIDATORS=[{'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator','OPTIONS':{'min_length':12}}])
class DemoBootstrapTests(TestCase):
    def test_disabled(self):
        with patch.dict('os.environ', {'MSIP_BOOTSTRAP_EMAIL':'','MSIP_BOOTSTRAP_PASSWORD':''}):
            call_command('bootstrap_demo_admin', stdout=StringIO())
        self.assertFalse(get_user_model().objects.exists())
    def test_initial_admin_and_no_reset(self):
        with patch.dict('os.environ', {'MSIP_BOOTSTRAP_EMAIL':'demo-admin@example.test','MSIP_BOOTSTRAP_PASSWORD':'SyntheticTest-Only!42'}):
            call_command('bootstrap_demo_admin', stdout=StringIO())
        u=get_user_model().objects.get(); self.assertTrue(u.is_superuser); original=u.password
        with patch.dict('os.environ', {'MSIP_BOOTSTRAP_EMAIL':'second@example.test','MSIP_BOOTSTRAP_PASSWORD':'DifferentSynthetic!42'}):
            call_command('bootstrap_demo_admin', stdout=StringIO())
        u.refresh_from_db(); self.assertEqual(u.password,original); self.assertEqual(get_user_model().objects.count(),1)
    def test_short_password_refused(self):
        with patch.dict('os.environ', {'MSIP_BOOTSTRAP_EMAIL':'demo-admin@example.test','MSIP_BOOTSTRAP_PASSWORD':'short'}):
            with self.assertRaises(CommandError): call_command('bootstrap_demo_admin',stdout=StringIO())
        self.assertFalse(get_user_model().objects.exists())
