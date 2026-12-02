"""Optional first-user creation for a fresh demo DB without a Render shell."""
import os
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

class Command(BaseCommand):
    help = 'Create an initial admin in an empty database using secret environment variables. Never resets accounts.'

    def handle(self, *args, **options):
        email = os.getenv('MSIP_BOOTSTRAP_EMAIL', '').strip().lower()
        password = os.getenv('MSIP_BOOTSTRAP_PASSWORD', '')
        if not email and not password:
            self.stdout.write('Demo admin bootstrap disabled.')
            return
        if not email or not password:
            raise CommandError('Both bootstrap variables are required.')
        User = get_user_model()
        with transaction.atomic():
            if User.objects.exists():
                self.stdout.write('Existing users detected; bootstrap skipped.')
                return
            try:
                validate_email(email)
                validate_password(password, User(email=email, role='admin'))
            except ValidationError:
                raise CommandError('Bootstrap email or password does not meet validation requirements.') from None
            User.objects.create_superuser(email=email, password=password)
        self.stdout.write(self.style.SUCCESS('Initial demo administrator created. Remove both bootstrap variables now.'))
