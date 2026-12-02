from django.contrib.auth.models import (
    AbstractUser,
    BaseUserManager,
)

from django.db import models
from django.db.models.functions import Lower

class UserManager(BaseUserManager):

    use_in_migrations = True

    def create_user(
        self,
        email,
        password=None,
        **extra_fields,
    ):

        if not email:
            raise ValueError("An email address is required.")

        email = self.normalize_email(email).strip().lower()

        user = self.model(
            email=email,
            **extra_fields,
        )

        user.set_password(password)

        user.save(using=self._db)

        return user

    def create_superuser(
        self,
        email,
        password=None,
        **extra_fields,
    ):

        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", "admin")

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError(
                "Superuser must have is_superuser=True."
            )

        if extra_fields.get("role") != "admin":
            raise ValueError(
                "Superuser must have the administrator role."
            )

        return self.create_user(
            email,
            password,
            **extra_fields,
        )

    def get_by_natural_key(self, username):

        return self.get(
            email__iexact=username.strip()
        )

class User(AbstractUser):

    class Role(models.TextChoices):

        ADMIN = "admin", "Administrator"

        MANAGEMENT = "management", "Management"

        AUDITOR = "auditor", "Auditor"

        BACKLINKER = "backlinker", "Backlinker"

    username = None

    email = models.EmailField(
        unique=True,
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.BACKLINKER,
    )

    USERNAME_FIELD = "email"

    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:

        verbose_name = "User"

        verbose_name_plural = "Users"

        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="accounts_user_email_ci_unique",
            )
        ]

    def save(self, *args, **kwargs):

        self.email = self.email.strip().lower()

        super().save(*args, **kwargs)

    def __str__(self):

        return self.email