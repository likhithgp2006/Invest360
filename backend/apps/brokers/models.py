from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .encryption import decrypt_token, encrypt_token


class UserBrokerCredential(models.Model):
    """
    Per-user encrypted broker API key/secret (Bring-Your-Own-Key mode).
    Required for personal-only APIs like Groww or personal Kite Connect apps.
    Never exposed to frontend JavaScript.
    """

    BROKER_CHOICES = [
        ("zerodha", "Zerodha Kite"),
        ("upstox", "Upstox"),
        ("groww", "Groww"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="broker_credentials",
        db_index=True,
    )
    broker_code = models.CharField(max_length=32, choices=BROKER_CHOICES)
    encrypted_api_key = models.TextField()
    encrypted_api_secret = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "broker_code"], name="uniq_user_broker_credential"
            )
        ]

    def set_api_key(self, raw_key: str) -> None:
        self.encrypted_api_key = encrypt_token(raw_key.strip())

    def get_api_key(self) -> str:
        return decrypt_token(self.encrypted_api_key)

    def set_api_secret(self, raw_secret: str) -> None:
        self.encrypted_api_secret = encrypt_token(raw_secret.strip())

    def get_api_secret(self) -> str:
        return decrypt_token(self.encrypted_api_secret)

    def masked_key(self) -> str:
        raw = self.get_api_key()
        if len(raw) <= 4:
            return "••••"
        return f"{'•' * 8}{raw[-4:]}"


class BrokerAccount(models.Model):
    BROKER_CHOICES = [
        ("zerodha", "Zerodha Kite"),
        ("upstox", "Upstox"),
        ("groww", "Groww"),
        ("cas_upload", "CAS / Mutual Fund Statement"),
        ("other", "Other / Statement Upload"),
    ]

    CONNECTION_TYPE_CHOICES = [
        ("oauth", "Official Read-Only OAuth"),
        ("csv_only", "Statement Upload (CSV / Excel)"),
        ("cas_upload", "CAS Statement Upload (PDF / CSV)"),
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
        db_index=True,
    )
    broker_code = models.CharField(max_length=32, choices=BROKER_CHOICES)
    broker_name = models.CharField(max_length=100)
    account_label = models.CharField(max_length=120, blank=True)
    broker_user_id = models.CharField(max_length=120, blank=True, default="")
    connection_type = models.CharField(
        max_length=20, choices=CONNECTION_TYPE_CHOICES, default="oauth"
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    used_byok = models.BooleanField(default=False)

    encrypted_access_token = models.TextField(blank=True, default="")
    encrypted_refresh_token = models.TextField(blank=True, default="")
    token_expires_at = models.DateTimeField(null=True, blank=True)

    oauth_state = models.CharField(max_length=128, blank=True, default="", db_index=True)
    oauth_state_expires_at = models.DateTimeField(null=True, blank=True)
    consent_given_at = models.DateTimeField(null=True, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_sync_error = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "broker_code", "broker_user_id"],
                condition=Q(broker_user_id__gt=""),
                name="uniq_user_broker_uid",
            )
        ]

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
        if self.connection_type in ("csv_only", "cas_upload"):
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

    def is_oauth_state_valid(self, state: str) -> bool:
        if not state or not self.oauth_state or state != self.oauth_state:
            return False
        if self.oauth_state_expires_at and timezone.now() > self.oauth_state_expires_at:
            return False
        return True

    def clear_tokens(self) -> None:
        self.encrypted_access_token = ""
        self.encrypted_refresh_token = ""
        self.token_expires_at = None
        self.oauth_state = ""
        self.oauth_state_expires_at = None
