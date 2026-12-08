"""
Real public exchange quote fallback for synced equity holdings when a broker
account does not include a live-data subscription (e.g. Groww without market-data plan).
Returns real exchange market prices and timestamps; never invents prices.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from typing import Optional

import requests


def _fetch_single_quote(symbol: str, exchange: str) -> tuple[Optional[Decimal], Optional[datetime]]:
    clean_sym = (symbol or "").strip().upper().removesuffix("-EQ").replace(".NS", "").replace(".BO", "")
    if not clean_sym:
        return None, None

    suffixes = [".BO", ".NS"] if (exchange or "").upper() == "BSE" else [".NS", ".BO"]
    headers = {"User-Agent": "Mozilla/5.0 (compatible; Invest360/1.0)"}

    for suffix in suffixes:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{clean_sym}{suffix}"
        try:
            resp = requests.get(
                url,
                params={"range": "1d", "interval": "1d"},
                headers=headers,
                timeout=6,
            )
            if resp.status_code != 200:
                continue
            payload = resp.json()
            result = ((payload.get("chart") or {}).get("result") or [None])[0]
            if not result:
                continue
            meta = result.get("meta") or {}
            price_raw = meta.get("regularMarketPrice")
            if price_raw is None:
                continue
            price = Decimal(str(price_raw)).quantize(Decimal("0.01"))
            ts_raw = meta.get("regularMarketTime")
            ts = (
                datetime.fromtimestamp(int(ts_raw), tz=dt_timezone.utc)
                if ts_raw
                else None
            )
            return price, ts
        except Exception:
            continue

    return None, None


def fetch_public_market_prices(
    items: list[tuple[str, str]],
) -> dict[tuple[str, str], tuple[Optional[Decimal], Optional[datetime]]]:
    """
    Fetch real exchange prices in parallel for a list of (symbol, exchange) pairs.
    """
    unique_pairs = list(dict.fromkeys((s.upper(), (e or "NSE").upper()) for s, e in items if s))
    results: dict[tuple[str, str], tuple[Optional[Decimal], Optional[datetime]]] = {}
    if not unique_pairs:
        return results

    with ThreadPoolExecutor(max_workers=8) as pool:
        future_map = {
            pool.submit(_fetch_single_quote, sym, exch): (sym, exch)
            for sym, exch in unique_pairs
        }
        for fut in as_completed(future_map):
            pair = future_map[fut]
            try:
                results[pair] = fut.result()
            except Exception:
                results[pair] = (None, None)
    return results
