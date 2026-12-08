from rest_framework import serializers

from apps.portfolio.models import Holding
from .models import Goal


class GoalSerializer(serializers.ModelSerializer):
    current_amount = serializers.SerializerMethodField()
    progress_pct = serializers.SerializerMethodField()
    remaining_amount = serializers.SerializerMethodField()

    class Meta:
        model = Goal
        fields = [
            "id",
            "title",
            "category",
            "target_amount",
            "target_date",
            "allocation_pct",
            "linked_symbols",
            "notes",
            "current_amount",
            "progress_pct",
            "remaining_amount",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "current_amount", "progress_pct", "remaining_amount", "created_at", "updated_at"]

    def validate_target_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Target amount must be greater than zero.")
        return value

    def validate_allocation_pct(self, value):
        if value < 0 or value > 100:
            raise serializers.ValidationError("Allocation percentage must be between 0 and 100.")
        return value

    def _compute_current_amount(self, obj: Goal) -> float:
        holdings = self.context.get("holdings")
        if holdings is None:
            holdings = list(Holding.objects.filter(user=obj.user))
        if not holdings:
            return 0.0

        symbols = {str(s).strip().upper() for s in (obj.linked_symbols or []) if str(s).strip()}
        if symbols:
            matched = sum(float(h.current_value) for h in holdings if h.symbol.upper() in symbols)
            return round(matched, 2)

        total_val = sum(float(h.current_value) for h in holdings)
        pct = float(obj.allocation_pct or 0)
        if pct > 0:
            return round(total_val * (pct / 100.0), 2)
        return round(total_val, 2)

    def get_current_amount(self, obj: Goal) -> float:
        return self._compute_current_amount(obj)

    def get_progress_pct(self, obj: Goal) -> float:
        target = float(obj.target_amount or 0)
        if target <= 0:
            return 0.0
        cur = self._compute_current_amount(obj)
        return round(min(100.0, (cur / target) * 100.0), 1)

    def get_remaining_amount(self, obj: Goal) -> float:
        target = float(obj.target_amount or 0)
        cur = self._compute_current_amount(obj)
        return round(max(0.0, target - cur), 2)
