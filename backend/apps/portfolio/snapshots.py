from decimal import Decimal
from django.utils import timezone

from apps.brokers.models import BrokerAccount
from .models import Holding, PortfolioSnapshot


def create_portfolio_snapshot(user) -> PortfolioSnapshot:
    """Compute consolidated totals across all active accounts and persist a PortfolioSnapshot."""
    holdings = Holding.objects.filter(user=user).select_related("broker_account")
    total_invested = Decimal("0.00")
    current_value = Decimal("0.00")
    unrealized_pnl = Decimal("0.00")
    realized_pnl = Decimal("0.00")
    broker_breakdown: dict[str, dict[str, float]] = {}

    for h in holdings:
        inv = h.invested_value
        cur = h.current_value
        pnl = h.unrealized_pnl
        total_invested += inv
        current_value += cur
        unrealized_pnl += pnl
        realized_pnl += h.realized_pnl

        bname = h.broker_account.broker_name
        entry = broker_breakdown.setdefault(
            bname, {"invested": 0.0, "current_value": 0.0, "holdings": 0}
        )
        entry["invested"] = round(entry["invested"] + float(inv), 2)
        entry["current_value"] = round(entry["current_value"] + float(cur), 2)
        entry["holdings"] += 1

    accounts_count = (
        BrokerAccount.objects.filter(user=user)
        .exclude(status="disconnected")
        .count()
    )

    return PortfolioSnapshot.objects.create(
        user=user,
        recorded_at=timezone.now(),
        total_invested=total_invested,
        current_value=current_value,
        unrealized_pnl=unrealized_pnl,
        realized_pnl=realized_pnl,
        holdings_count=holdings.count(),
        accounts_count=accounts_count,
        broker_breakdown=broker_breakdown,
    )
