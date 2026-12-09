from decimal import Decimal
from django.conf import settings
from django.db import models


class Goal(models.Model):
    CATEGORY_CHOICES = [
        ("education", "Education"),
        ("travel", "Travel"),
        ("housing", "Buying a House"),
        ("retirement", "Retirement"),
        ("emergency", "Emergency Fund"),
        ("wealth", "Wealth Creation"),
        ("other", "Other"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="goals"
    )
    title = models.CharField(max_length=150)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default="wealth")
    target_amount = models.DecimalField(max_digits=18, decimal_places=2)
    target_date = models.DateField(null=True, blank=True)
    allocation_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Percentage of total synced portfolio attributed to this goal.",
    )
    linked_symbols = models.JSONField(
        default=list,
        blank=True,
        help_text="Optional list of stock/MF symbols linked to this goal.",
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["target_date", "-created_at"]
        indexes = [
            models.Index(fields=["user"]),
        ]

    def __str__(self) -> str:
        return f"{self.title} (₹{self.target_amount})"
