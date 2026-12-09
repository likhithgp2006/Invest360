"""
Portfolio analytics, P&L, duplicate investment detector, health score,
smart observations, and what-if simulator computed strictly from real synced/imported data.
"""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from django.utils import timezone
import pandas as pd

from apps.brokers.models import BrokerAccount
from .models import Holding, PortfolioSnapshot, Transaction


def _compute_xirr(cashflows: list[tuple[datetime, float]]) -> Optional[float]:
    """
    Compute annualized XIRR (%) using Newton-Raphson on (date, cashflow) pairs.
    Outflows (BUY) are negative, inflows (SELL / current valuation) are positive.
    Returns None if cashflows do not contain both positive and negative values.
    """
    if len(cashflows) < 2:
        return None
    has_pos = any(cf > 0 for _, cf in cashflows)
    has_neg = any(cf < 0 for _, cf in cashflows)
    if not (has_pos and has_neg):
        return None

    t0 = min(dt for dt, _ in cashflows)
    years = [((dt - t0).total_seconds() / (365.0 * 86400.0)) for dt, _ in cashflows]
    amounts = [cf for _, cf in cashflows]

    if max(years) < (1.0 / 365.0):
        return None

    rate = 0.12
    for _ in range(60):
        npv = 0.0
        d_npv = 0.0
        for y, a in zip(years, amounts):
            denom = (1.0 + rate) ** y
            if denom == 0:
                return None
            npv += a / denom
            if y != 0:
                d_npv -= y * a / ((1.0 + rate) ** (y + 1.0))
        if abs(npv) < 1e-6:
            return round(rate * 100.0, 2)
        if abs(d_npv) < 1e-9:
            break
        next_rate = rate - (npv / d_npv)
        if next_rate <= -0.99 or next_rate > 50.0:
            break
        rate = next_rate
    return round(rate * 100.0, 2) if -0.99 < rate < 50.0 else None


def _canonical_security_key(holding: Holding) -> str:
    if holding.isin:
        return holding.isin.strip().upper()
    sym = holding.symbol.strip().upper()
    return sym.replace(".NS", "").replace(".BO", "").removesuffix("-EQ")


def _build_holdings_df(holdings: list[Holding]) -> pd.DataFrame:
    if not holdings:
        return pd.DataFrame()
    rows = []
    for h in holdings:
        rows.append(
            {
                "id": h.id,
                "broker_account_id": h.broker_account_id,
                "broker_name": h.broker_account.broker_name,
                "broker_code": h.broker_account.broker_code,
                "account_label": h.broker_account.account_label or h.broker_account.broker_name,
                "isin": h.isin,
                "symbol": h.symbol,
                "canonical_key": _canonical_security_key(h),
                "exchange": h.exchange,
                "company": h.company,
                "sector": h.sector or "Unclassified",
                "asset_type": h.asset_type,
                "quantity": float(h.quantity),
                "average_price": float(h.average_price),
                "last_price": float(h.last_price) if h.last_price is not None else None,
                "price_available": h.price_available,
                "price_timestamp": h.price_timestamp.isoformat() if h.price_timestamp else None,
                "invested_value": float(h.invested_value),
                "current_value": float(h.current_value),
                "unrealized_pnl": float(h.unrealized_pnl),
                "realized_pnl": float(h.realized_pnl),
                "return_pct": h.return_pct,
            }
        )
    return pd.DataFrame(rows)


def compute_dashboard_summary(user) -> dict[str, Any]:
    accounts = list(BrokerAccount.objects.filter(user=user).prefetch_related("holdings"))
    holdings = list(Holding.objects.filter(user=user).select_related("broker_account"))

    total_invested = round(sum(float(h.invested_value) for h in holdings), 2)
    current_value = round(sum(float(h.current_value) for h in holdings), 2)
    unrealized_pnl = round(sum(float(h.unrealized_pnl) for h in holdings), 2)
    tx_realized = sum(
        float(t.realized_pnl or 0)
        for t in Transaction.objects.filter(user=user, tx_type="SELL")
    )
    holding_realized = sum(float(h.realized_pnl) for h in holdings)
    realized_pnl = round(tx_realized + holding_realized, 2)
    overall_return_pct = (
        round((unrealized_pnl / total_invested) * 100, 2) if total_invested > 0 else 0.0
    )

    price_unavailable_count = sum(1 for h in holdings if not h.price_available)

    stock_holdings = [h for h in holdings if h.asset_type != "mutual_fund"]
    mf_holdings = [h for h in holdings if h.asset_type == "mutual_fund"]

    def _bucket_stats(bucket):
        inv = round(sum(float(h.invested_value) for h in bucket), 2)
        cur = round(sum(float(h.current_value) for h in bucket), 2)
        pnl = round(sum(float(h.unrealized_pnl) for h in bucket), 2)
        ret = round((pnl / inv) * 100, 2) if inv > 0 else 0.0
        return {
            "count": len(bucket),
            "invested": inv,
            "current_value": cur,
            "unrealized_pnl": pnl,
            "return_pct": ret,
        }

    broker_chips = []
    latest_sync = None
    for acc in accounts:
        if acc.last_synced_at and (latest_sync is None or acc.last_synced_at > latest_sync):
            latest_sync = acc.last_synced_at
        acc_holdings = list(acc.holdings.all())
        acc_invested = round(sum(float(h.invested_value) for h in acc_holdings), 2)
        acc_current = round(sum(float(h.current_value) for h in acc_holdings), 2)
        broker_chips.append(
            {
                "id": acc.id,
                "broker_code": acc.broker_code,
                "broker_name": acc.broker_name,
                "account_label": acc.account_label or acc.broker_name,
                "status": acc.status,
                "connection_type": acc.connection_type,
                "last_synced_at": acc.last_synced_at.isoformat() if acc.last_synced_at else None,
                "last_sync_error": acc.last_sync_error,
                "holdings_count": len(acc_holdings),
                "invested_value": acc_invested,
                "current_value": acc_current,
            }
        )

    return {
        "is_empty": len(accounts) == 0 and len(holdings) == 0,
        "has_holdings": len(holdings) > 0,
        "total_invested": total_invested,
        "current_value": current_value,
        "overall_pnl": unrealized_pnl,
        "unrealized_pnl": unrealized_pnl,
        "realized_pnl": realized_pnl,
        "overall_return_pct": overall_return_pct,
        "holdings_count": len(holdings),
        "accounts_count": len([a for a in accounts if a.status != "disconnected"]),
        "price_unavailable_count": price_unavailable_count,
        "last_synced_at": latest_sync.isoformat() if latest_sync else None,
        "stocks_summary": _bucket_stats(stock_holdings),
        "mutual_funds_summary": _bucket_stats(mf_holdings),
        "broker_summary": broker_chips,
    }


def _compute_health_score(
    df: pd.DataFrame,
    sector_rows: list[dict[str, Any]],
    broker_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    if df.empty or df["current_value"].sum() <= 0:
        return {
            "score": None,
            "grade": "Insufficient Data",
            "factors": [],
        }

    total_val = df["current_value"].sum()
    company_grouped = df.groupby("canonical_key")["current_value"].sum()
    weights = (company_grouped / total_val).values
    hhi = float((weights**2).sum())  # 0..1 (1 = single stock)
    n_companies = len(company_grouped)
    n_sectors = len([s for s in sector_rows if s["sector"] != "Unclassified"])
    top_company_pct = float(weights.max() * 100)
    top_sector_pct = max((s["share_pct"] for s in sector_rows), default=0.0)

    # 1. Diversification Breadth (max 35)
    company_pts = min(n_companies * 2.5, 20.0)
    sector_pts = min(n_sectors * 3.0, 15.0)
    breadth_score = round(company_pts + sector_pts, 1)

    # 2. Concentration Control (max 35)
    company_penalty = max(0.0, (top_company_pct - 15.0) * 0.6)
    sector_penalty = max(0.0, (top_sector_pct - 30.0) * 0.4)
    concentration_score = round(max(0.0, 35.0 - company_penalty - sector_penalty), 1)

    # 3. Balance & Pricing Completeness (max 30)
    # Rewards avoiding extreme HHI (>0.25) and having priced holdings
    hhi_score = round(max(0.0, (1.0 - min(hhi, 1.0)) * 22.0), 1)
    asset_types_count = df["asset_type"].nunique()
    asset_pts = min(asset_types_count * 4.0, 8.0)
    balance_score = round(hhi_score + asset_pts, 1)

    total_score = round(min(100.0, breadth_score + concentration_score + balance_score), 1)
    if total_score >= 75:
        grade = "Strong"
    elif total_score >= 55:
        grade = "Moderate"
    else:
        grade = "Concentrated"

    return {
        "score": total_score,
        "grade": grade,
        "hhi": round(hhi, 4),
        "top_company_pct": round(top_company_pct, 2),
        "top_sector_pct": round(top_sector_pct, 2),
        "factors": [
            {
                "name": "Diversification Breadth",
                "score": breadth_score,
                "max": 35,
                "detail": f"{n_companies} distinct securities across {max(n_sectors, 1)} classified sector(s).",
            },
            {
                "name": "Concentration Control",
                "score": concentration_score,
                "max": 35,
                "detail": f"Largest holding is {top_company_pct:.1f}% and largest sector is {top_sector_pct:.1f}%.",
            },
            {
                "name": "Portfolio Balance (HHI & Asset Mix)",
                "score": balance_score,
                "max": 30,
                "detail": f"Concentration index (HHI) is {hhi:.3f} across {asset_types_count} asset class(es).",
            },
        ],
    }


def _generate_observations(
    df: pd.DataFrame,
    sector_rows: list[dict[str, Any]],
    broker_rows: list[dict[str, Any]],
    duplicates_count: int,
    snapshots: list[PortfolioSnapshot],
) -> list[dict[str, str]]:
    """
    Strictly factual, data-driven observations from the user's synced/imported holdings.
    Never generates buy/sell recommendations or price predictions.
    """
    if df.empty:
        return []

    observations: list[dict[str, str]] = []
    total_val = float(df["current_value"].sum())

    if sector_rows:
        top_sector = sector_rows[0]
        if top_sector["share_pct"] >= 35:
            observations.append(
                {
                    "severity": "warning" if top_sector["share_pct"] >= 50 else "info",
                    "title": "Sector Concentration",
                    "message": (
                        f"Your portfolio has {top_sector['share_pct']:.1f}% exposure to the "
                        f"{top_sector['sector']} sector."
                    ),
                }
            )

    if total_val > 0:
        by_company = (
            df.groupby("canonical_key")
            .agg({"company": "first", "symbol": "first", "current_value": "sum"})
            .sort_values("current_value", ascending=False)
        )
        top_row = by_company.iloc[0]
        top_pct = (float(top_row["current_value"]) / total_val) * 100
        if top_pct >= 20:
            observations.append(
                {
                    "severity": "warning" if top_pct >= 30 else "info",
                    "title": "Single-Company Weight",
                    "message": (
                        f"{top_row['symbol']} ({top_row['company']}) represents "
                        f"{top_pct:.1f}% of your combined portfolio value."
                    ),
                }
            )

    if duplicates_count > 0:
        observations.append(
            {
                "severity": "info",
                "title": "Overlapping Holdings Across Accounts",
                "message": (
                    f"You hold {duplicates_count} security/securities across multiple "
                    f"broker accounts."
                ),
            }
        )

    if len(broker_rows) > 1:
        observations.append(
            {
                "severity": "positive",
                "title": "Multi-Broker Distribution",
                "message": f"Your investments are tracked across {len(broker_rows)} broker accounts.",
            }
        )

    if len(snapshots) >= 2:
        prev_val = float(snapshots[-2].current_value)
        curr_val = float(snapshots[-1].current_value)
        diff = curr_val - prev_val
        if prev_val > 0 and abs(diff) >= 1:
            pct = (diff / prev_val) * 100
            direction = "increased" if diff > 0 else "decreased"
            observations.append(
                {
                    "severity": "positive" if diff > 0 else "info",
                    "title": "Snapshot Trend",
                    "message": (
                        f"Your portfolio value {direction} by ₹{abs(diff):,.2f} "
                        f"({pct:+.2f}%) compared with your previous snapshot."
                    ),
                }
            )

    unclassified = df[df["sector"] == "Unclassified"]
    if not unclassified.empty:
        observations.append(
            {
                "severity": "info",
                "title": "Unclassified Securities",
                "message": (
                    f"{len(unclassified)} holding(s) do not have a mapped sector and are labeled 'Unclassified'."
                ),
            }
        )

    return observations


def compute_duplicates(user) -> dict[str, Any]:
    holdings = list(Holding.objects.filter(user=user).select_related("broker_account"))
    if not holdings:
        return {"duplicates": [], "total_overlapping_value": 0.0, "count": 0}

    total_portfolio_value = sum(float(h.current_value) for h in holdings)
    grouped: dict[str, list[Holding]] = defaultdict(list)
    for h in holdings:
        grouped[_canonical_security_key(h)].append(h)

    duplicates = []
    total_overlapping_val = 0.0
    for key, items in grouped.items():
        account_ids = {h.broker_account_id for h in items}
        if len(account_ids) < 2 and len(items) < 2:
            continue

        total_qty = sum(float(h.quantity) for h in items)
        total_inv = round(sum(float(h.invested_value) for h in items), 2)
        total_cur = round(sum(float(h.current_value) for h in items), 2)
        total_pnl = round(total_cur - total_inv, 2)
        weight_pct = (
            round((total_cur / total_portfolio_value) * 100, 2)
            if total_portfolio_value > 0
            else 0.0
        )
        total_overlapping_val += total_cur

        duplicates.append(
            {
                "canonical_key": key,
                "symbol": items[0].symbol,
                "isin": items[0].isin,
                "company": items[0].company,
                "sector": items[0].sector,
                "accounts_count": len(account_ids),
                "entries_count": len(items),
                "total_quantity": round(total_qty, 4),
                "total_invested": total_inv,
                "total_current_value": total_cur,
                "total_pnl": total_pnl,
                "portfolio_weight_pct": weight_pct,
                "breakdown": [
                    {
                        "holding_id": h.id,
                        "broker_account_id": h.broker_account_id,
                        "broker_name": h.broker_account.broker_name,
                        "account_label": h.broker_account.account_label or h.broker_account.broker_name,
                        "quantity": float(h.quantity),
                        "average_price": float(h.average_price),
                        "invested_value": float(h.invested_value),
                        "current_value": float(h.current_value),
                        "share_of_holding_pct": (
                            round((float(h.current_value) / total_cur) * 100, 1)
                            if total_cur > 0
                            else 0.0
                        ),
                    }
                    for h in items
                ],
            }
        )

    duplicates.sort(key=lambda d: d["total_current_value"], reverse=True)
    return {
        "count": len(duplicates),
        "total_overlapping_value": round(total_overlapping_val, 2),
        "duplicates": duplicates,
    }


def compute_analytics(user, asset_type: str = "") -> dict[str, Any]:
    qs = Holding.objects.filter(user=user).select_related("broker_account")
    if asset_type == "STOCK":
        qs = qs.exclude(asset_type="mutual_fund")
    elif asset_type == "MUTUAL_FUND":
        qs = qs.filter(asset_type="mutual_fund")
    holdings = list(qs)
    df = _build_holdings_df(holdings)
    if df.empty:
        return {
            "is_empty": True,
            "highest_company": None,
            "highest_sector": None,
            "highest_broker": None,
            "sector_allocation": [],
            "broker_allocation": [],
            "asset_allocation": [],
            "company_performance": [],
            "health_score": _compute_health_score(df, [], []),
            "observations": [],
        }

    total_val = float(df["current_value"].sum())

    # Sector allocation
    sec_grp = (
        df.groupby("sector", as_index=False)
        .agg({"invested_value": "sum", "current_value": "sum", "unrealized_pnl": "sum", "id": "count"})
        .sort_values("current_value", ascending=False)
    )
    sector_rows = []
    for _, r in sec_grp.iterrows():
        cur = round(float(r["current_value"]), 2)
        sector_rows.append(
            {
                "sector": r["sector"],
                "invested": round(float(r["invested_value"]), 2),
                "current_value": cur,
                "pnl": round(float(r["unrealized_pnl"]), 2),
                "holdings_count": int(r["id"]),
                "share_pct": round((cur / total_val) * 100, 2) if total_val > 0 else 0.0,
            }
        )

    # Broker allocation
    brk_grp = (
        df.groupby(["broker_account_id", "broker_name", "account_label"], as_index=False)
        .agg({"invested_value": "sum", "current_value": "sum", "unrealized_pnl": "sum", "id": "count"})
        .sort_values("current_value", ascending=False)
    )
    broker_rows = []
    for _, r in brk_grp.iterrows():
        cur = round(float(r["current_value"]), 2)
        broker_rows.append(
            {
                "broker_account_id": int(r["broker_account_id"]),
                "broker_name": r["broker_name"],
                "account_label": r["account_label"],
                "invested": round(float(r["invested_value"]), 2),
                "current_value": cur,
                "pnl": round(float(r["unrealized_pnl"]), 2),
                "holdings_count": int(r["id"]),
                "share_pct": round((cur / total_val) * 100, 2) if total_val > 0 else 0.0,
            }
        )

    # Asset allocation
    ast_grp = (
        df.groupby("asset_type", as_index=False)
        .agg({"invested_value": "sum", "current_value": "sum", "id": "count"})
        .sort_values("current_value", ascending=False)
    )
    asset_rows = [
        {
            "asset_type": r["asset_type"],
            "invested": round(float(r["invested_value"]), 2),
            "current_value": round(float(r["current_value"]), 2),
            "holdings_count": int(r["id"]),
            "share_pct": round((float(r["current_value"]) / total_val) * 100, 2) if total_val > 0 else 0.0,
        }
        for _, r in ast_grp.iterrows()
    ]

    # Company performance (consolidated across brokers)
    comp_grp = (
        df.groupby("canonical_key", as_index=False)
        .agg(
            {
                "symbol": "first",
                "company": "first",
                "sector": "first",
                "invested_value": "sum",
                "current_value": "sum",
                "unrealized_pnl": "sum",
                "quantity": "sum",
            }
        )
        .sort_values("current_value", ascending=False)
    )
    company_rows = []
    for _, r in comp_grp.iterrows():
        inv = round(float(r["invested_value"]), 2)
        cur = round(float(r["current_value"]), 2)
        pnl = round(float(r["unrealized_pnl"]), 2)
        ret_pct = round((pnl / inv) * 100, 2) if inv > 0 else 0.0
        company_rows.append(
            {
                "symbol": r["symbol"],
                "company": r["company"],
                "sector": r["sector"],
                "quantity": round(float(r["quantity"]), 4),
                "invested": inv,
                "current_value": cur,
                "pnl": pnl,
                "return_pct": ret_pct,
                "share_pct": round((cur / total_val) * 100, 2) if total_val > 0 else 0.0,
            }
        )

    dup_info = compute_duplicates(user)
    snapshots = list(PortfolioSnapshot.objects.filter(user=user).order_by("recorded_at")[:30])
    health = _compute_health_score(df, sector_rows, broker_rows)
    observations = _generate_observations(df, sector_rows, broker_rows, dup_info["count"], snapshots)

    return {
        "is_empty": False,
        "highest_company": company_rows[0] if company_rows else None,
        "highest_sector": sector_rows[0] if sector_rows else None,
        "highest_broker": broker_rows[0] if broker_rows else None,
        "sector_allocation": sector_rows,
        "broker_allocation": broker_rows,
        "asset_allocation": asset_rows,
        "company_performance": company_rows,
        "health_score": health,
        "observations": observations,
    }


def compute_pnl_report(user) -> dict[str, Any]:
    holdings = list(Holding.objects.filter(user=user).select_related("broker_account"))
    sell_txs = list(Transaction.objects.filter(user=user, tx_type="SELL").select_related("broker_account"))

    total_invested = round(sum(float(h.invested_value) for h in holdings), 2)
    current_value = round(sum(float(h.current_value) for h in holdings), 2)
    unrealized_pnl = round(sum(float(h.unrealized_pnl) for h in holdings), 2)
    realized_from_tx = round(sum(float(t.realized_pnl or 0) for t in sell_txs), 2)
    realized_from_holdings = round(sum(float(h.realized_pnl) for h in holdings), 2)
    realized_pnl = round(realized_from_tx + realized_from_holdings, 2)
    overall_pnl = round(unrealized_pnl + realized_pnl, 2)
    overall_return_pct = (
        round((unrealized_pnl / total_invested) * 100, 2) if total_invested > 0 else 0.0
    )

    items = []
    for h in holdings:
        items.append(
            {
                "id": h.id,
                "symbol": h.symbol,
                "company": h.company,
                "sector": h.sector,
                "broker_name": h.broker_account.broker_name,
                "quantity": float(h.quantity),
                "average_price": float(h.average_price),
                "last_price": float(h.last_price) if h.last_price is not None else None,
                "price_available": h.price_available,
                "price_timestamp": h.price_timestamp.isoformat() if h.price_timestamp else None,
                "invested_value": float(h.invested_value),
                "current_value": float(h.current_value),
                "unrealized_pnl": float(h.unrealized_pnl),
                "realized_pnl": float(h.realized_pnl),
                "return_pct": h.return_pct,
            }
        )
    items.sort(key=lambda x: x["unrealized_pnl"], reverse=True)

    return {
        "total_invested": total_invested,
        "current_value": current_value,
        "unrealized_pnl": unrealized_pnl,
        "realized_pnl": realized_pnl,
        "overall_pnl": overall_pnl,
        "overall_return_pct": overall_return_pct,
        "holdings": items,
        "realized_trades_count": len(sell_txs),
    }


def compute_mutual_funds(user) -> dict[str, Any]:
    """
    Consolidated Mutual Fund analytics across all connected brokers and imported CAS/CSV statements.
    Includes category allocation, AMC allocation, SIP vs lump-sum split, and XIRR per scheme & overall.
    """
    mf_holdings = list(
        Holding.objects.filter(user=user, asset_type="mutual_fund").select_related("broker_account")
    )
    if not mf_holdings:
        return {
            "is_empty": True,
            "total_invested": 0.0,
            "current_value": 0.0,
            "unrealized_pnl": 0.0,
            "overall_return_pct": 0.0,
            "overall_xirr": None,
            "funds_count": 0,
            "platforms_count": 0,
            "sip_count": 0,
            "lumpsum_count": 0,
            "platform_breakdown": [],
            "category_allocation": [],
            "amc_allocation": [],
            "overlapping_schemes": [],
            "funds": [],
        }

    total_invested = round(sum(float(h.invested_value) for h in mf_holdings), 2)
    current_value = round(sum(float(h.current_value) for h in mf_holdings), 2)
    unrealized_pnl = round(sum(float(h.unrealized_pnl) for h in mf_holdings), 2)
    overall_return_pct = (
        round((unrealized_pnl / total_invested) * 100, 2) if total_invested > 0 else 0.0
    )

    mf_txs = list(Transaction.objects.filter(user=user, exchange="MF"))
    txs_by_key: dict[str, list[Transaction]] = defaultdict(list)
    sip_count = 0
    lumpsum_count = 0
    for tx in mf_txs:
        key = tx.isin.strip().upper() if tx.isin else tx.symbol.strip().upper()
        txs_by_key[key].append(tx)
        if "SIP" in (tx.notes or "").upper():
            sip_count += 1
        elif tx.tx_type == "BUY":
            lumpsum_count += 1

    now = timezone.now()
    by_platform: dict[int, dict[str, Any]] = {}
    by_category: dict[str, float] = defaultdict(float)
    by_amc: dict[str, float] = defaultdict(float)
    by_scheme: dict[str, list[Holding]] = defaultdict(list)
    overall_cashflows: list[tuple[datetime, float]] = []
    funds = []

    for h in mf_holdings:
        inv = float(h.invested_value)
        cur = float(h.current_value)
        pnl = float(h.unrealized_pnl)
        acct_id = h.broker_account_id
        p_entry = by_platform.setdefault(
            acct_id,
            {
                "broker_account_id": acct_id,
                "broker_name": h.broker_account.broker_name,
                "account_label": h.broker_account.account_label or h.broker_account.broker_name,
                "invested": 0.0,
                "current_value": 0.0,
                "pnl": 0.0,
                "funds_count": 0,
            },
        )
        p_entry["invested"] = round(p_entry["invested"] + inv, 2)
        p_entry["current_value"] = round(p_entry["current_value"] + cur, 2)
        p_entry["pnl"] = round(p_entry["pnl"] + pnl, 2)
        p_entry["funds_count"] += 1

        cat = h.mf_category or "Equity"
        amc = h.amc or (h.company.split()[0] if h.company else "Other AMC")
        by_category[cat] += cur
        by_amc[amc] += cur

        scheme_key = h.isin.strip().upper() if h.isin else h.company.strip().upper()
        by_scheme[scheme_key].append(h)

        # Build XIRR cashflows for this scheme
        tx_key = h.isin.strip().upper() if h.isin else h.symbol.strip().upper()
        scheme_cfs: list[tuple[datetime, float]] = []
        for tx in txs_by_key.get(tx_key, []):
            amt = float(tx.total_amount)
            cf = -amt if tx.tx_type == "BUY" else amt
            scheme_cfs.append((tx.executed_at, cf))
            overall_cashflows.append((tx.executed_at, cf))
        if not scheme_cfs and inv > 0:
            scheme_cfs.append((h.created_at, -inv))
            overall_cashflows.append((h.created_at, -inv))
        scheme_cfs.append((now, cur))
        scheme_xirr = _compute_xirr(scheme_cfs)

        funds.append(
            {
                "id": h.id,
                "symbol": h.symbol,
                "scheme_name": h.company or h.symbol,
                "isin": h.isin,
                "folio_number": h.folio_number,
                "mf_category": cat,
                "plan_type": h.plan_type,
                "amc": amc,
                "broker_name": h.broker_account.broker_name,
                "account_label": h.broker_account.account_label or h.broker_account.broker_name,
                "units": float(h.quantity),
                "avg_nav": float(h.average_price),
                "current_nav": float(h.last_price) if h.last_price is not None else None,
                "price_available": h.price_available,
                "price_timestamp": h.price_timestamp.isoformat() if h.price_timestamp else None,
                "invested_value": inv,
                "current_value": cur,
                "unrealized_pnl": pnl,
                "return_pct": h.return_pct,
                "xirr": scheme_xirr,
            }
        )

    if overall_cashflows and current_value > 0:
        overall_cashflows.append((now, current_value))
    overall_xirr = _compute_xirr(overall_cashflows)

    platform_breakdown = sorted(
        by_platform.values(), key=lambda x: x["current_value"], reverse=True
    )
    for p in platform_breakdown:
        p["share_pct"] = (
            round((p["current_value"] / current_value) * 100, 2) if current_value > 0 else 0.0
        )

    category_allocation = sorted(
        [
            {
                "category": k,
                "current_value": round(v, 2),
                "share_pct": round((v / current_value) * 100, 2) if current_value > 0 else 0.0,
            }
            for k, v in by_category.items()
        ],
        key=lambda x: x["current_value"],
        reverse=True,
    )

    amc_allocation = sorted(
        [
            {
                "amc": k,
                "current_value": round(v, 2),
                "share_pct": round((v / current_value) * 100, 2) if current_value > 0 else 0.0,
            }
            for k, v in by_amc.items()
        ],
        key=lambda x: x["current_value"],
        reverse=True,
    )

    overlapping_schemes = []
    for key, items in by_scheme.items():
        acct_ids = {i.broker_account_id for i in items}
        folios = {i.folio_number for i in items if i.folio_number}
        if len(acct_ids) >= 2 or len(folios) >= 2 or len(items) >= 2:
            overlapping_schemes.append(
                {
                    "scheme_name": items[0].company or items[0].symbol,
                    "isin": items[0].isin,
                    "platforms": [i.broker_account.account_label or i.broker_account.broker_name for i in items],
                    "folios": list(folios),
                    "total_current_value": round(sum(float(i.current_value) for i in items), 2),
                }
            )

    funds.sort(key=lambda x: x["current_value"], reverse=True)
    return {
        "is_empty": False,
        "total_invested": total_invested,
        "current_value": current_value,
        "unrealized_pnl": unrealized_pnl,
        "overall_return_pct": overall_return_pct,
        "overall_xirr": overall_xirr,
        "funds_count": len(funds),
        "platforms_count": len(platform_breakdown),
        "sip_count": sip_count,
        "lumpsum_count": lumpsum_count,
        "platform_breakdown": platform_breakdown,
        "category_allocation": category_allocation,
        "amc_allocation": amc_allocation,
        "overlapping_schemes": overlapping_schemes,
        "funds": funds,
    }


def run_what_if_simulation(user, adjustments: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Recomputes portfolio sector allocation, top-company weight, HHI, and health score
    given hypothetical rupee deltas (`delta_amount`) per symbol or new hypothetical positions.
    """
    holdings = list(Holding.objects.filter(user=user).select_related("broker_account"))
    df = _build_holdings_df(holdings)

    if df.empty and not adjustments:
        return {"is_empty": True, "baseline": None, "simulated": None}

    # Baseline metrics
    baseline_analytics = compute_analytics(user)

    # Apply adjustments on a copy of grouped holdings by symbol
    sim_rows = {}
    if not df.empty:
        for _, r in df.iterrows():
            sym = r["symbol"]
            if sym not in sim_rows:
                sim_rows[sym] = {
                    "symbol": sym,
                    "canonical_key": r["canonical_key"],
                    "company": r["company"],
                    "sector": r["sector"],
                    "asset_type": r["asset_type"],
                    "current_value": 0.0,
                    "invested_value": 0.0,
                }
            sim_rows[sym]["current_value"] += float(r["current_value"])
            sim_rows[sym]["invested_value"] += float(r["invested_value"])

    for adj in adjustments:
        sym = str(adj.get("symbol", "")).strip().upper()
        if not sym:
            continue
        delta = float(adj.get("delta_amount", 0) or 0)
        if sym not in sim_rows:
            if delta <= 0:
                continue
            sim_rows[sym] = {
                "symbol": sym,
                "canonical_key": sym,
                "company": adj.get("company") or sym,
                "sector": adj.get("sector") or "Unclassified",
                "asset_type": adj.get("asset_type") or "equity",
                "current_value": delta,
                "invested_value": delta,
            }
        else:
            sim_rows[sym]["current_value"] = max(0.0, sim_rows[sym]["current_value"] + delta)
            sim_rows[sym]["invested_value"] = max(0.0, sim_rows[sym]["invested_value"] + delta)

    sim_list = [v for v in sim_rows.values() if v["current_value"] > 0]
    if not sim_list:
        return {
            "is_empty": True,
            "baseline": baseline_analytics,
            "simulated": None,
        }

    sim_df = pd.DataFrame(sim_list)
    total_sim_val = float(sim_df["current_value"].sum())

    sec_grp = (
        sim_df.groupby("sector", as_index=False)
        .agg({"current_value": "sum", "invested_value": "sum"})
        .sort_values("current_value", ascending=False)
    )
    sim_sectors = [
        {
            "sector": r["sector"],
            "current_value": round(float(r["current_value"]), 2),
            "share_pct": round((float(r["current_value"]) / total_sim_val) * 100, 2)
            if total_sim_val > 0
            else 0.0,
        }
        for _, r in sec_grp.iterrows()
    ]
    sim_health = _compute_health_score(sim_df, sim_sectors, [])

    sim_companies = [
        {
            "symbol": r["symbol"],
            "company": r["company"],
            "sector": r["sector"],
            "current_value": round(float(r["current_value"]), 2),
            "share_pct": round((float(r["current_value"]) / total_sim_val) * 100, 2)
            if total_sim_val > 0
            else 0.0,
        }
        for r in sorted(sim_list, key=lambda x: x["current_value"], reverse=True)
    ]

    return {
        "is_empty": False,
        "baseline": {
            "total_value": round(float(df["current_value"].sum()), 2) if not df.empty else 0.0,
            "sector_allocation": baseline_analytics.get("sector_allocation", []),
            "health_score": baseline_analytics.get("health_score"),
        },
        "simulated": {
            "total_value": round(total_sim_val, 2),
            "sector_allocation": sim_sectors,
            "company_allocation": sim_companies,
            "health_score": sim_health,
        },
    }
