from django.conf import settings
from django.db import models
from django.utils import timezone

from .encryption import decrypt_token, encrypt_token


class BrokerAccount(models.Model):
    BROKER_CHOICES = [
        ("zerodha", "Zerodha Kite"),
        ("upstox", "Upstox"),
        ("groww", "Groww"),
        ("other", "Other / Statement Upload"),
    ]

    CONNECTION_TYPE_CHOICES = [
        ("oauth", "Official Read-Only OAuth"),
        ("csv_only", "Statement Upload (CSV / Excel)"),
    ]

    STATUS_CHOICES = [
        ("pending", "Pending Authorization"),
        ("connected", "Connected"),
        ("token_expired", "Token Expired"),
        ("sync_failed", "Sync Failed"),
        ("disconnected", "Disconnected"),
        ("csv_only", "Statement Account"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="broker_accounts",
    )
    broker_code = models.CharField(max_length=32, choices=BROKER_CHOICES)
    broker_name = models.CharField(max_length=100)
    account_label = models.CharField(max_length=120, blank=True)
    broker_user_id = models.CharField(max_length=120, blank=True)
    connection_type = models.CharField(
        max_length=20, choices=CONNECTION_TYPE_CHOICES, default="oauth"
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")

    encrypted_access_token = models.TextField(blank=True, default="")
    encrypted_refresh_token = models.TextField(blank=True, default="")
    token_expires_at = models.DateTimeField(null=True, blank=True)

    oauth_state = models.CharField(max_length=128, blank=True, default="", db_index=True)
    consent_given_at = models.DateTimeField(null=True, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_sync_error = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]

    def __str__(self) -> str:
        label = self.account_label or self.broker_user_id or self.broker_name
        return f"{self.user_id}:{self.broker_code}:{label}"

    def set_access_token(self, token: str) -> None:
        self.encrypted_access_token = encrypt_token(token)

    def get_access_token(self) -> str:
        return decrypt_token(self.encrypted_access_token)

    def set_refresh_token(self, token: str) -> None:
        self.encrypted_refresh_token = encrypt_token(token)

    def get_refresh_token(self) -> str:
        return decrypt_token(self.encrypted_refresh_token)

    def is_token_expired(self) -> bool:
        if self.connection_type == "csv_only":
            return False
        if not self.encrypted_access_token:
            return True
        if self.token_expires_at:
            exp = self.token_expires_at
            if timezone.is_naive(exp):
                exp = timezone.make_aware(exp, timezone.get_current_timezone())
            if timezone.now() >= exp:
                return True
        return False

    def clear_tokens(self) -> None:
        self.encrypted_access_token = ""
        self.encrypted_refresh_token = ""
        self.token_expires_at = None
        self.oauth_state = ""
