from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom Invest360 user authenticating via email."""

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150, blank=True)
    preferred_theme = models.CharField(
        max_length=10,
        choices=[("light", "Light"), ("dark", "Dark"), ("system", "System")],
        default="system",
    )
    privacy_accepted_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def __str__(self) -> str:
        return self.email
