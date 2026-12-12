from decimal import Decimal
from django.conf import settings
from django.db import models


class PaperAccount(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="paper_account",
        db_index=True,
    )
    starting_cash = models.DecimalField(
        max_digits=18, decimal_places=2, default=Decimal("1000000.00")
    )
    virtual_cash = models.DecimalField(
        max_digits=18, decimal_places=2, default=Decimal("1000000.00")
    )
    sim_date = models.CharField(max_length=16, default="2026-10-01")
    scenario_name = models.CharField(max_length=64, default="Autumn 2026 Replay")
    reset_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class PaperOrder(models.Model):
    SIDE_CHOICES = [("BUY", "Buy"), ("SELL", "Sell")]
    TYPE_CHOICES = [
        ("MARKET", "Market"),
        ("LIMIT", "Limit"),
        ("STOP_LOSS", "Stop-Loss"),
    ]
    STATUS_CHOICES = [
        ("open", "Open"),
        ("executed", "Executed"),
        ("cancelled", "Cancelled"),
        ("rejected", "Rejected"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="paper_orders",
        db_index=True,
    )
    symbol = models.CharField(max_length=32, db_index=True)
    exchange = models.CharField(max_length=16, default="NSE")
    side = models.CharField(max_length=8, choices=SIDE_CHOICES)
    order_type = models.CharField(max_length=16, choices=TYPE_CHOICES)
    qty = models.IntegerField()
    limit_price = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    trigger_price = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="open")
    reject_reason = models.CharField(max_length=255, blank=True, default="")
    placed_at = models.DateTimeField(auto_now_add=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    fill_price = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    charges = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    price_source = models.CharField(max_length=64, default="Historical replay")
    sim_date = models.CharField(max_length=16, blank=True, default="")
    idempotency_key = models.CharField(max_length=80, blank=True, default="", db_index=True)

    class Meta:
        ordering = ["-placed_at"]
        indexes = [models.Index(fields=["user", "status"])]


class PaperPosition(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="paper_positions",
        db_index=True,
    )
    symbol = models.CharField(max_length=32)
    exchange = models.CharField(max_length=16, default="NSE")
    qty = models.IntegerField(default=0)
    avg_price = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "symbol"], name="uniq_user_paper_position")
        ]


class PaperJournal(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="paper_journal",
        db_index=True,
    )
    order = models.OneToOneField(
        PaperOrder, on_delete=models.CASCADE, related_name="journal"
    )
    reason = models.TextField(blank=True, default="")
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class PaperWatchlist(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="paper_watchlist",
        db_index=True,
    )
    symbol = models.CharField(max_length=32)
    exchange = models.CharField(max_length=16, default="NSE")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "symbol"], name="uniq_user_paper_watchlist")
        ]
        ordering = ["-added_at"]


class StrategyRun(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="strategy_runs",
        db_index=True,
    )
    template = models.CharField(max_length=40)
    symbol = models.CharField(max_length=32)
    start_date = models.CharField(max_length=16)
    end_date = models.CharField(max_length=16)
    starting_capital = models.DecimalField(max_digits=18, decimal_places=2)
    params_json = models.JSONField(default=dict)
    metrics_json = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "created_at"])]
