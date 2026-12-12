"""
Validated historical OHLCV CSV loader for /data/historical/<SYMBOL>.csv.
Rejects bad rows, sorts ascending by date, and reports date gaps.
Supports dev-only DEMO_DATA=True synthetic dataset (default False).
"""
import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Any

from django.conf import settings

HISTORICAL_DIR = Path(settings.PROJECT_ROOT) / "data" / "historical"


def is_demo_data_enabled() -> bool:
    return bool(getattr(settings, "DEMO_DATA", False))


def load_symbols_catalog() -> list[dict[str, Any]]:
    path = HISTORICAL_DIR / "symbols.json"
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _generate_synthetic_bars(symbol: str) -> list[dict[str, Any]]:
    """Dev-only synthetic dataset used ONLY when DEMO_DATA=True."""
    bars = []
    px = 1000.0
    start = date(2026, 9, 1)
    for i in range(60):
        d = start + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        delta = ((i % 7) - 3) * 4.5
        o = round(px, 2)
        c = round(max(100.0, px + delta), 2)
        h = round(max(o, c) + 6.0, 2)
        l = round(min(o, c) - 6.0, 2)
        bars.append(
            {
                "date": d.isoformat(),
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 100000 + i * 1000,
            }
        )
        px = c
    return bars


def load_historical_bars(symbol: str) -> dict[str, Any]:
    clean_sym = Path((symbol or "").strip().upper()).name
    if is_demo_data_enabled():
        return {
            "symbol": clean_sym,
            "bars": _generate_synthetic_bars(clean_sym),
            "rejected_rows": 0,
            "gaps": [],
            "is_synthetic": True,
        }

    csv_path = HISTORICAL_DIR / f"{clean_sym}.csv"
    if not csv_path.is_file():
        raise FileNotFoundError(f"Historical dataset not found for symbol '{clean_sym}'.")

    bars_by_date: dict[str, dict[str, Any]] = {}
    rejected = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                dt_str = (row.get("date") or "").strip()
                datetime.strptime(dt_str, "%Y-%m-%d")
                o = float(row["open"])
                h = float(row["high"])
                l = float(row["low"])
                c = float(row["close"])
                v = int(float(row.get("volume") or 0))
                if o <= 0 or h <= 0 or l <= 0 or c <= 0 or h < l:
                    rejected += 1
                    continue
                bars_by_date[dt_str] = {
                    "date": dt_str,
                    "open": o,
                    "high": h,
                    "low": l,
                    "close": c,
                    "volume": v,
                }
            except Exception:
                rejected += 1

    sorted_dates = sorted(bars_by_date.keys())
    bars = [bars_by_date[d] for d in sorted_dates]

    # Report gaps > 4 calendar days (beyond normal weekend/holiday)
    gaps: list[str] = []
    for i in range(1, len(sorted_dates)):
        d_prev = date.fromisoformat(sorted_dates[i - 1])
        d_curr = date.fromisoformat(sorted_dates[i])
        if (d_curr - d_prev).days > 4:
            gaps.append(f"{sorted_dates[i - 1]} -> {sorted_dates[i]}")

    return {
        "symbol": clean_sym,
        "bars": bars,
        "rejected_rows": rejected,
        "gaps": gaps,
        "is_synthetic": False,
    }
