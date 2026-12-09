"""
Official AMFI India daily Mutual Fund NAV lookup.
Fetches https://www.amfiindia.com/spages/NAVAll.txt and caches in memory per day.
Never invents NAVs; returns (None, None) if unavailable.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import threading
from typing import Optional

from django.utils import timezone
import requests

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[Decimal, Optional[datetime]]] = {}
_CACHE_LOADED_AT: Optional[datetime] = None


def _parse_amfi_date(raw: str) -> Optional[datetime]:
    raw = (raw or "").strip()
    if not raw:
        return None
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(raw, fmt)
            return timezone.make_aware(dt, timezone.get_current_timezone())
        except ValueError:
            continue
    return None


def refresh_amfi_nav_cache(force: bool = False) -> int:
    global _CACHE, _CACHE_LOADED_AT
    with _LOCK:
        if (
            not force
            and _CACHE_LOADED_AT is not None
            and (timezone.now() - _CACHE_LOADED_AT).total_seconds() < 12 * 3600
            and _CACHE
        ):
            return len(_CACHE)

        try:
            resp = requests.get(
                AMFI_NAV_URL,
                headers={"User-Agent": "Invest360/1.0"},
                timeout=15,
            )
            if resp.status_code != 200:
                return len(_CACHE)
        except requests.RequestException:
            return len(_CACHE)

        new_map: dict[str, tuple[Decimal, Optional[datetime]]] = {}
        for line in resp.text.splitlines():
            parts = [p.strip() for p in line.split(";")]
            if len(parts) < 6:
                continue
            _scheme_code, isin_1, isin_2, scheme_name, nav_raw, date_raw = parts[:6]
            try:
                nav = Decimal(nav_raw)
            except InvalidOperation:
                continue
            nav_dt = _parse_amfi_date(date_raw)
            for isin in (isin_1, isin_2):
                clean_isin = isin.upper()
                if clean_isin and clean_isin != "-" and clean_isin.startswith("INF"):
                    new_map[clean_isin] = (nav, nav_dt)
            if scheme_name:
                new_map[f"NAME:{scheme_name.upper()}"] = (nav, nav_dt)

        if new_map:
            _CACHE = new_map
            _CACHE_LOADED_AT = timezone.now()
        return len(_CACHE)


def lookup_amfi_nav(isin: str = "", scheme_name: str = "") -> tuple[Optional[Decimal], Optional[datetime]]:
    if not _CACHE:
        refresh_amfi_nav_cache(force=False)
    clean_isin = (isin or "").strip().upper()
    if clean_isin and clean_isin in _CACHE:
        return _CACHE[clean_isin]
    clean_name = (scheme_name or "").strip().upper()
    if clean_name and f"NAME:{clean_name}" in _CACHE:
        return _CACHE[f"NAME:{clean_name}"]
    return None, None
