from rest_framework import serializers

from .models import BrokerAccount


class BrokerAccountSerializer(serializers.ModelSerializer):
    holdings_count = serializers.SerializerMethodField()
    invested_value = serializers.SerializerMethodField()
    current_value = serializers.SerializerMethodField()
    is_expired = serializers.SerializerMethodField()

    class Meta:
        model = BrokerAccount
        fields = [
            "id",
            "broker_code",
            "broker_name",
            "account_label",
            "broker_user_id",
            "connection_type",
            "status",
            "used_byok",
            "token_expires_at",
            "consent_given_at",
            "last_synced_at",
            "last_sync_error",
            "created_at",
            "updated_at",
            "holdings_count",
            "invested_value",
            "current_value",
            "is_expired",
        ]
        read_only_fields = fields

    def get_holdings_count(self, obj: BrokerAccount) -> int:
        return obj.holdings.count()

    def get_invested_value(self, obj: BrokerAccount) -> float:
        return round(sum(float(h.invested_value) for h in obj.holdings.all()), 2)

    def get_current_value(self, obj: BrokerAccount) -> float:
        return round(sum(float(h.current_value) for h in obj.holdings.all()), 2)

    def get_is_expired(self, obj: BrokerAccount) -> bool:
        return obj.is_token_expired()


class CreateStatementAccountSerializer(serializers.Serializer):
    broker_code = serializers.ChoiceField(
        choices=["zerodha", "upstox", "groww", "cas_upload", "other"], default="other"
    )
    broker_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    account_label = serializers.CharField(max_length=120, required=False, allow_blank=True)
    connection_type = serializers.ChoiceField(
        choices=["csv_only", "cas_upload"], default="csv_only", required=False
    )
