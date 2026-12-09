from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.brokers.models import BrokerAccount


class Holding(models.Model):
    ASSET_TYPES = [
        ("equity", "Equity"),
        ("mutual_fund", "Mutual Fund"),
        ("etf", "ETF"),
        ("other", "Other"),
    ]
    SOURCE_KINDS = [
        ("holding", "Demat Holding"),
        ("position", "Open Position"),
        ("csv_import", "Statement Import"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="holdings"
    )
    broker_account = models.ForeignKey(
        BrokerAccount, on_delete=models.CASCADE, related_name="holdings"
    )
    isin = models.CharField(max_length=20, blank=True, default="", db_index=True)
    symbol = models.CharField(max_length=64, db_index=True)
    exchange = models.CharField(max_length=16, default="NSE")
    company = models.CharField(max_length=200)
    sector = models.CharField(max_length=100, default="Unclassified")
    asset_type = models.CharField(max_length=20, choices=ASSET_TYPES, default="equity")
    source_kind = models.CharField(max_length=20, choices=SOURCE_KINDS, default="holding")

    quantity = models.DecimalField(max_digits=18, decimal_places=6)
    average_price = models.DecimalField(max_digits=18, decimal_places=4)
    last_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    price_timestamp = models.DateTimeField(null=True, blank=True)
    realized_pnl = models.DecimalField(max_digits=18, decimal_places=4, default=Decimal("0"))

    # Mutual Fund specific normalized metadata
    folio_number = models.CharField(max_length=64, blank=True, default="")
    mf_category = models.CharField(max_length=40, blank=True, default="")
    plan_type = models.CharField(max_length=20, blank=True, default="")
    amc = models.CharField(max_length=120, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "symbol"]
        indexes = [
            models.Index(fields=["user"]),
            models.Index(fields=["user", "symbol"]),
            models.Index(fields=["user", "isin"]),
            models.Index(fields=["user", "asset_type"]),
        ]

    def __str__(self) -> str:
        return f"{self.symbol} ({self.quantity}) @ {self.broker_account.broker_name}"

    @property
    def invested_value(self) -> Decimal:
        return (self.quantity * self.average_price).quantize(Decimal("0.01"))

    @property
    def price_available(self) -> bool:
        return self.last_price is not None

    @property
    def current_value(self) -> Decimal:
        """
        Return mark-to-market value using last known price, or invested_value if never priced.
        UI inspects `price_available` and `price_timestamp` to flag unavailable live prices.
        """
        unit_price = self.last_price if self.last_price is not None else self.average_price
        return (self.quantity * unit_price).quantize(Decimal("0.01"))

    @property
    def unrealized_pnl(self) -> Decimal:
        if self.last_price is None:
            return Decimal("0.00")
        return (self.current_value - self.invested_value).quantize(Decimal("0.01"))

    @property
    def return_pct(self) -> float:
        inv = self.invested_value
        if not inv or self.last_price is None:
            return 0.0
        return round(float((self.unrealized_pnl / inv) * Decimal("100")), 2)


class Transaction(models.Model):
    TX_TYPES = [
        ("BUY", "Buy"),
        ("SELL", "Sell"),
        ("DIVIDEND", "Dividend"),
        ("SPLIT", "Split"),
        ("BONUS", "Bonus"),
    ]
    SOURCE_CHOICES = [
        ("broker_api", "Confirmed Broker Trade"),
        ("csv_import", "Imported Statement"),
        ("snapshot_inferred", "Inferred from Snapshot"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions"
    )
    broker_account = models.ForeignKey(
        BrokerAccount, on_delete=models.CASCADE, related_name="transactions"
    )
    holding = models.ForeignKey(
        Holding, on_delete=models.SET_NULL, null=True, blank=True, related_name="transactions"
    )
    external_trade_id = models.CharField(max_length=100, blank=True, default="", db_index=True)
    symbol = models.CharField(max_length=64, db_index=True)
    isin = models.CharField(max_length=20, blank=True, default="")
    exchange = models.CharField(max_length=16, default="NSE")
    company = models.CharField(max_length=200)
    sector = models.CharField(max_length=100, default="Unclassified")

    tx_type = models.CharField(max_length=16, choices=TX_TYPES)
    quantity = models.DecimalField(max_digits=18, decimal_places=6)
    price = models.DecimalField(max_digits=18, decimal_places=4)
    total_amount = models.DecimalField(max_digits=18, decimal_places=2)
    realized_pnl = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)

    executed_at = models.DateTimeField(db_index=True)
    source = models.CharField(max_length=24, choices=SOURCE_CHOICES, default="csv_import")
    is_confirmed = models.BooleanField(default=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-executed_at", "-created_at"]
        indexes = [
            models.Index(fields=["user", "executed_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.tx_type} {self.quantity} {self.symbol} @ {self.price}"


class StockPrice(models.Model):
    symbol = models.CharField(max_length=64, db_index=True)
    isin = models.CharField(max_length=20, blank=True, default="")
    exchange = models.CharField(max_length=16, default="NSE")
    price = models.DecimalField(max_digits=18, decimal_places=4)
    recorded_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-recorded_at"]


class PortfolioSnapshot(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="snapshots"
    )
    recorded_at = models.DateTimeField(default=timezone.now, db_index=True)
    total_invested = models.DecimalField(max_digits=18, decimal_places=2)
    current_value = models.DecimalField(max_digits=18, decimal_places=2)
    unrealized_pnl = models.DecimalField(max_digits=18, decimal_places=2)
    realized_pnl = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    holdings_count = models.IntegerField(default=0)
    accounts_count = models.IntegerField(default=0)
    broker_breakdown = models.JSONField(default=dict)

    class Meta:
        ordering = ["recorded_at"]
        indexes = [
            models.Index(fields=["user", "recorded_at"]),
        ]
