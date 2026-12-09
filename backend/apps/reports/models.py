from django.conf import settings
from django.db import models


class GeneratedReport(models.Model):
    REPORT_TYPES = [
        ("complete", "Complete Investment Report"),
        ("broker_wise", "Broker-Wise Investment Report"),
        ("pnl", "Profit & Loss Report"),
        ("sector_wise", "Sector-Wise Allocation Report"),
        ("monthly_performance", "Monthly Performance Report"),
        ("tax_summary", "Consolidated Capital Gains Report"),
    ]
    FORMAT_CHOICES = [
        ("pdf", "PDF"),
        ("xlsx", "Excel (.xlsx)"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports"
    )
    report_type = models.CharField(max_length=32, choices=REPORT_TYPES)
    file_format = models.CharField(max_length=8, choices=FORMAT_CHOICES)
    title = models.CharField(max_length=160)
    rows_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.file_format})"
