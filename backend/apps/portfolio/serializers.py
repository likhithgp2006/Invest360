from rest_framework import serializers

from .models import Holding, PortfolioSnapshot, Transaction


class HoldingSerializer(serializers.ModelSerializer):
    broker_name = serializers.CharField(source="broker_account.broker_name", read_only=True)
    broker_code = serializers.CharField(source="broker_account.broker_code", read_only=True)
    account_label = serializers.CharField(source="broker_account.account_label", read_only=True)
    invested_value = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    current_value = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    unrealized_pnl = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    return_pct = serializers.FloatField(read_only=True)
    price_available = serializers.BooleanField(read_only=True)

    class Meta:
        model = Holding
        fields = [
            "id",
            "broker_account",
            "broker_name",
            "broker_code",
            "account_label",
            "isin",
            "symbol",
            "exchange",
            "company",
            "sector",
            "asset_type",
            "source_kind",
            "quantity",
            "average_price",
            "last_price",
            "price_available",
            "price_timestamp",
            "invested_value",
            "current_value",
            "unrealized_pnl",
            "realized_pnl",
            "return_pct",
            "folio_number",
            "mf_category",
            "plan_type",
            "amc",
            "updated_at",
        ]


class TransactionSerializer(serializers.ModelSerializer):
    broker_name = serializers.CharField(source="broker_account.broker_name", read_only=True)
    account_label = serializers.CharField(source="broker_account.account_label", read_only=True)

    class Meta:
        model = Transaction
        fields = [
            "id",
            "broker_account",
            "broker_name",
            "account_label",
            "external_trade_id",
            "symbol",
            "isin",
            "exchange",
            "company",
            "sector",
            "tx_type",
            "quantity",
            "price",
            "total_amount",
            "realized_pnl",
            "executed_at",
            "source",
            "is_confirmed",
            "notes",
        ]


class PortfolioSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortfolioSnapshot
        fields = [
            "id",
            "recorded_at",
            "total_invested",
            "current_value",
            "unrealized_pnl",
            "realized_pnl",
            "holdings_count",
            "accounts_count",
            "broker_breakdown",
        ]
