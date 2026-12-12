"""
Configurable trade charges calculator driven by /config/charges.json.
Never hard-codes statutory rates in logic.
"""
from decimal import Decimal
import json
from pathlib import Path
from typing import Any

from django.conf import settings

CHARGES_CONFIG_PATH = Path(settings.PROJECT_ROOT) / "config" / "charges.json"


def load_charges_config() -> dict[str, Any]:
    return json.loads(CHARGES_CONFIG_PATH.read_text(encoding="utf-8"))


def calculate_charges(
    side: str,
    turnover: Decimal | float,
    include_charges: bool = True,
) -> dict[str, Any]:
    cfg = load_charges_config()
    if not include_charges or float(turnover) <= 0:
        return {
            "brokerage": 0.0,
            "stt": 0.0,
            "exchange_txn": 0.0,
            "sebi": 0.0,
            "stamp_duty": 0.0,
            "gst": 0.0,
            "total_charges": 0.0,
            "note": cfg.get("note", ""),
        }

    eq = cfg["equity_delivery"]
    t = float(turnover)
    side_u = (side or "BUY").upper()

    brokerage = min(
        t * (float(eq["brokerage_pct"]) / 100.0),
        float(eq["brokerage_flat_max"]),
    ) if float(eq["brokerage_flat_max"]) > 0 else t * (float(eq["brokerage_pct"]) / 100.0)
    stt = round(t * (float(eq["stt_pct"]) / 100.0), 2)
    exchange_txn = round(t * (float(eq["exchange_txn_pct"]) / 100.0), 2)
    sebi = round(t * (float(eq["sebi_turnover_pct"]) / 100.0), 2)
    stamp_duty = round(t * (float(eq["stamp_duty_buy_pct"]) / 100.0), 2) if side_u == "BUY" else 0.0
    gst = round((brokerage + exchange_txn + sebi) * (float(eq["gst_pct_on_fees"]) / 100.0), 2)
    total = round(brokerage + stt + exchange_txn + sebi + stamp_duty + gst, 2)

    return {
        "brokerage": round(brokerage, 2),
        "stt": stt,
        "exchange_txn": exchange_txn,
        "sebi": sebi,
        "stamp_duty": stamp_duty,
        "gst": gst,
        "total_charges": total,
        "note": cfg.get("note", ""),
    }
