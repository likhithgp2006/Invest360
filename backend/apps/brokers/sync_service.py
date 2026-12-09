"""
Broker synchronization service.
Fetches read-only holdings, positions, and trades via the broker adapter,
normalizes into Holding/StockPrice/Transaction tables, and records a PortfolioSnapshot.
"""
from decimal import Decimal
import logging
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.portfolio.models import Holding, StockPrice, Transaction
from apps.portfolio.snapshots import create_portfolio_snapshot
from .adapters import (
    BrokerAPIError,
    BrokerTokenExpiredError,
    get_adapter_for_user,
)
from .market_prices import fetch_public_market_prices
from .models import BrokerAccount

logger = logging.getLogger(__name__)


def sync_broker_account(account: BrokerAccount) -> dict[str, Any]:
    """
    Synchronize a single OAuth-connected broker account.
    Returns a summary dict with status, synced_count, and error (if any).
    """
    if account.connection_type in ("csv_only", "cas_upload"):
        return {
            "account_id": account.id,
            "broker": account.broker_name,
            "status": account.status,
            "synced_count": account.holdings.count(),
            "message": "Statement-only account; upload a new CAS/CSV/Excel file to update.",
        }

    if account.is_token_expired():
        account.status = "token_expired"
        account.last_sync_error = "Access token expired. Please reconnect your broker account."
        account.save(update_fields=["status", "last_sync_error", "updated_at"])
        return {
            "account_id": account.id,
            "broker": account.broker_name,
            "status": "token_expired",
            "synced_count": 0,
            "error": account.last_sync_error,
        }

    access_token = account.get_access_token()
    if not access_token:
        account.status = "token_expired"
        account.last_sync_error = "No valid access token stored. Please reconnect."
        account.save(update_fields=["status", "last_sync_error", "updated_at"])
        return {
            "account_id": account.id,
            "broker": account.broker_name,
            "status": "token_expired",
            "synced_count": 0,
            "error": account.last_sync_error,
        }

    try:
        adapter, _used_byok = get_adapter_for_user(account.broker_code, account.user)
        raw_holdings = adapter.fetch_holdings(access_token)
        raw_positions = adapter.fetch_positions(access_token)
        raw_trades = adapter.fetch_trades(access_token)
    except BrokerTokenExpiredError as exc:
        account.status = "token_expired"
        account.last_sync_error = str(exc)
        account.save(update_fields=["status", "last_sync_error", "updated_at"])
        return {
            "account_id": account.id,
            "broker": account.broker_name,
            "status": "token_expired",
            "synced_count": 0,
            "error": str(exc),
        }
    except BrokerAPIError as exc:
        account.status = "sync_failed"
        account.last_sync_error = str(exc)
        account.save(update_fields=["status", "last_sync_error", "updated_at"])
        return {
            "account_id": account.id,
            "broker": account.broker_name,
            "status": "sync_failed",
            "synced_count": 0,
            "error": str(exc),
        }

    combined = raw_holdings + raw_positions
    now = timezone.now()

    # If the broker API didn't return live prices (e.g. no live-data subscription),
    # fetch real NSE/BSE exchange quotes for unpriced equity/ETF holdings.
    missing_pairs = [
        (item.symbol, item.exchange)
        for item in combined
        if item.last_price is None and item.asset_type in ("equity", "etf")
    ]
    if missing_pairs:
        public_quotes = fetch_public_market_prices(missing_pairs)
        for item in combined:
            if item.last_price is None:
                px, ts = public_quotes.get((item.symbol.upper(), (item.exchange or "NSE").upper()), (None, None))
                if px is not None:
                    item.last_price = px
                    item.price_timestamp = ts or now

    with transaction.atomic():
        # Preserve previous quantities & last known prices by (symbol, exchange, source_kind)
        existing_holdings = list(
            Holding.objects.filter(broker_account=account, source_kind__in=["holding", "position"])
        )
        prev_by_key = {
            (h.symbol, h.exchange, h.source_kind): h for h in existing_holdings
        }

        # Record confirmed API trades first (deduplicated by external_trade_id)
        confirmed_symbols_today: set[str] = set()
        for t in raw_trades:
            if t.trade_id and Transaction.objects.filter(
                broker_account=account, external_trade_id=t.trade_id
            ).exists():
                confirmed_symbols_today.add(t.symbol)
                continue
            Transaction.objects.create(
                user=account.user,
                broker_account=account,
                external_trade_id=t.trade_id,
                symbol=t.symbol,
                isin=t.isin,
                exchange=t.exchange,
                company=t.company,
                tx_type=t.tx_type,
                quantity=t.quantity,
                price=t.price,
                total_amount=(t.quantity * t.price).quantize(Decimal("0.01")),
                executed_at=t.executed_at,
                source="broker_api",
                is_confirmed=True,
                notes=f"Synced from {account.broker_name} tradebook",
            )
            confirmed_symbols_today.add(t.symbol)

        # Replace OAuth-synced holdings/positions while preserving CSV-imported ones if any
        Holding.objects.filter(
            broker_account=account, source_kind__in=["holding", "position"]
        ).delete()

        new_keys = set()
        for item in combined:
            key = (item.symbol, item.exchange, item.source)
            new_keys.add(key)
            prev = prev_by_key.get(key)

            last_price = item.last_price
            price_ts = item.price_timestamp
            if last_price is None and prev and prev.last_price is not None:
                # Fall back to last known price with its timestamp when live price is unavailable
                last_price = prev.last_price
                price_ts = prev.price_timestamp

            holding = Holding.objects.create(
                user=account.user,
                broker_account=account,
                isin=item.isin,
                symbol=item.symbol,
                exchange=item.exchange,
                company=item.company,
                sector=item.sector,
                asset_type=item.asset_type,
                source_kind=item.source,
                quantity=item.quantity,
                average_price=item.average_price,
                last_price=last_price,
                price_timestamp=price_ts,
                folio_number=item.folio_number,
                mf_category=item.mf_category,
                plan_type=item.plan_type,
                amc=item.amc,
            )

            if last_price is not None:
                StockPrice.objects.create(
                    symbol=item.symbol,
                    isin=item.isin,
                    exchange=item.exchange,
                    price=last_price,
                    recorded_at=price_ts or now,
                )

            # Infer timeline delta from snapshot diff if not covered by a confirmed trade
            if prev is not None and item.symbol not in confirmed_symbols_today:
                delta_qty = item.quantity - prev.quantity
                if delta_qty != 0:
                    tx_type = "BUY" if delta_qty > 0 else "SELL"
                    abs_qty = abs(delta_qty)
                    unit_px = item.average_price or (last_price or Decimal("0"))
                    Transaction.objects.create(
                        user=account.user,
                        broker_account=account,
                        holding=holding,
                        symbol=item.symbol,
                        isin=item.isin,
                        exchange=item.exchange,
                        company=item.company,
                        sector=item.sector,
                        tx_type=tx_type,
                        quantity=abs_qty,
                        price=unit_px,
                        total_amount=(abs_qty * unit_px).quantize(Decimal("0.01")),
                        executed_at=now,
                        source="snapshot_inferred",
                        is_confirmed=False,
                        notes="Inferred from holding quantity change between sync snapshots",
                    )

        # Also check holdings that were completely exited since last sync
        for old_key, old_h in prev_by_key.items():
            if old_key not in new_keys and old_h.symbol not in confirmed_symbols_today:
                unit_px = old_h.last_price or old_h.average_price
                Transaction.objects.create(
                    user=account.user,
                    broker_account=account,
                    symbol=old_h.symbol,
                    isin=old_h.isin,
                    exchange=old_h.exchange,
                    company=old_h.company,
                    sector=old_h.sector,
                    tx_type="SELL",
                    quantity=old_h.quantity,
                    price=unit_px,
                    total_amount=(old_h.quantity * unit_px).quantize(Decimal("0.01")),
                    executed_at=now,
                    source="snapshot_inferred",
                    is_confirmed=False,
                    notes="Inferred full exit from snapshot difference",
                )

        account.status = "connected"
        account.last_synced_at = now
        account.last_sync_error = ""
        account.save(update_fields=["status", "last_synced_at", "last_sync_error", "updated_at"])

        create_portfolio_snapshot(account.user)

    logger.info("Synced broker account id=%s broker=%s holdings=%s", account.id, account.broker_code, len(combined))
    return {
        "account_id": account.id,
        "broker": account.broker_name,
        "status": "connected",
        "synced_count": len(combined),
    }


def sync_all_user_accounts(user) -> list[dict[str, Any]]:
    accounts = BrokerAccount.objects.filter(
        user=user, connection_type="oauth"
    ).exclude(status__in=["disconnected", "pending"])
    return [sync_broker_account(acc) for acc in accounts]
