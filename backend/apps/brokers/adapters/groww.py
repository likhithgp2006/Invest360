"""
Groww Trade API read-only adapter.
Uses backend GROWW_API_KEY and GROWW_API_SECRET from .env (never user credentials).
Handles daily 6:00 AM IST token expiry gracefully.
"""
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import time
from typing import Any, Optional
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from ..sector_map import resolve_sector
from .base import (
    BrokerAdapter,
    BrokerAPIError,
    BrokerConfigError,
    BrokerProfile,
    BrokerTokenExpiredError,
    NormalizedHolding,
    TokenExchangeResult,
)

IST = ZoneInfo("Asia/Kolkata")


def _next_groww_expiry() -> datetime:
    """Groww Trade API tokens expire daily at 06:00 AM IST."""
    now_ist = timezone.now().astimezone(IST)
    expiry_ist = now_ist.replace(hour=6, minute=0, second=0, microsecond=0)
    if now_ist >= expiry_ist:
        expiry_ist += timedelta(days=1)
    return expiry_ist


def _to_decimal(value: Any, default: Optional[Decimal] = Decimal("0")) -> Optional[Decimal]:
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except Exception:
        return default


class GrowwAdapter(BrokerAdapter):
    broker_code = "groww"
    broker_name = "Groww"
    BASE_URL = "https://api.groww.in/v1"

    @property
    def api_key(self) -> str:
        if self.custom_api_key:
            return self.custom_api_key
        if getattr(settings, "GROWW_ALLOW_SHARED_PLATFORM_KEY", False):
            return settings.GROWW_API_KEY
        return ""

    @property
    def api_secret(self) -> str:
        if self.custom_api_secret:
            return self.custom_api_secret
        if getattr(settings, "GROWW_ALLOW_SHARED_PLATFORM_KEY", False):
            return settings.GROWW_API_SECRET
        return ""

    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_secret)

    def _headers(self, access_token: str) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
            "X-API-VERSION": "1.0",
        }

    def connect(self, state: str, redirect_uri: Optional[str] = None) -> str:
        """
        Groww API keys are generated per Groww account (no shared multi-user OAuth login).
        Users provide their own Groww API Key & Secret in Settings (BYOK mode).
        """
        if not self.is_configured():
            raise BrokerConfigError(
                "Groww API keys are personal per account. Add your own Groww API Key & Secret in Settings → My Broker API Keys, or upload a CSV/CAS statement."
            )
        cb_uri = redirect_uri or settings.GROWW_REDIRECT_URI
        params = {"state": state, "flow": "api_key_token"}
        return f"{cb_uri}?{urlencode(params)}"

    def exchange_token(
        self, callback_params: dict[str, Any], redirect_uri: Optional[str] = None
    ) -> TokenExchangeResult:
        if not self.is_configured():
            raise BrokerConfigError(
                "Groww API credentials are missing for your account. Add them in Settings → My Broker API Keys."
            )

        timestamp = str(int(time.time()))
        checksum_input = f"{self.api_secret}{timestamp}"
        checksum = hashlib.sha256(checksum_input.encode("utf-8")).hexdigest()

        payload = self._request_with_backoff(
            "POST",
            f"{self.BASE_URL}/token/api/access",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json_body={
                "key_type": "approval",
                "checksum": checksum,
                "timestamp": timestamp,
            },
        )
        token_data = payload.get("payload") or payload
        access_token = token_data.get("token") or token_data.get("access_token") or ""
        if not access_token:
            raise BrokerAPIError("Groww did not return an access token.")
        expiry_raw = token_data.get("expiry")
        expires_at = _next_groww_expiry()
        if expiry_raw:
            try:
                parsed_exp = datetime.fromisoformat(str(expiry_raw).replace("Z", "+00:00"))
                if timezone.is_naive(parsed_exp):
                    parsed_exp = timezone.make_aware(parsed_exp, IST)
                expires_at = parsed_exp
            except Exception:
                pass
        return TokenExchangeResult(
            access_token=access_token,
            expires_at=expires_at,
            broker_user_id=token_data.get("ucc") or token_data.get("user_id") or "",
        )

    def fetch_profile(self, access_token: str) -> BrokerProfile:
        try:
            payload = self._request_with_backoff(
                "GET",
                f"{self.BASE_URL}/user/profile",
                headers=self._headers(access_token),
            )
            data = payload.get("payload") or payload.get("data") or payload
            return BrokerProfile(
                broker_user_id=str(data.get("ucc") or data.get("user_id") or "GROWW"),
                user_name=data.get("name") or data.get("user_name") or "",
                email=data.get("email") or "",
            )
        except BrokerTokenExpiredError:
            raise
        except BrokerAPIError:
            return BrokerProfile(broker_user_id="GROWW")

    def _fetch_ltp_map(self, access_token: str, exchange_symbols: list[str]) -> dict[str, Decimal]:
        """
        Fetch read-only Last Traded Price (LTP) from Groww Live Data API
        since /holdings/user does not include current market prices.
        """
        ltp_map: dict[str, Decimal] = {}
        if not exchange_symbols:
            return ltp_map
        # Batch in chunks of 50 symbols per Groww API limits
        for i in range(0, len(exchange_symbols), 50):
            chunk = exchange_symbols[i : i + 50]
            try:
                payload = self._request_with_backoff(
                    "GET",
                    f"{self.BASE_URL}/live-data/ltp",
                    headers=self._headers(access_token),
                    params={
                        "segment": "CASH",
                        "exchange_symbols": ",".join(chunk),
                    },
                )
            except BrokerAPIError:
                # Live market data (/live-data/ltp) may return 403 if the user's Groww plan
                # does not include a market-data subscription; fall back to unpriced holdings
                # without invalidating the valid holdings session.
                continue

            raw_prices = payload.get("payload") or payload.get("data") or {}
            if not isinstance(raw_prices, dict):
                continue
            for key, val in raw_prices.items():
                price_val = val.get("ltp") if isinstance(val, dict) else val
                dec = _to_decimal(price_val, None)
                if dec is not None:
                    ltp_map[str(key).upper()] = dec
        return ltp_map

    def fetch_holdings(self, access_token: str) -> list[NormalizedHolding]:
        now = timezone.now()
        payload = self._request_with_backoff(
            "GET",
            f"{self.BASE_URL}/holdings/user",
            headers=self._headers(access_token),
        )
        raw_items = payload.get("payload") or payload.get("holdings") or payload.get("data") or []
        if isinstance(raw_items, dict):
            raw_items = raw_items.get("holdings") or []

        # Collect symbols missing LTP so we can query Groww's read-only LTP endpoint
        needed_ltp_keys: list[str] = []
        for item in raw_items:
            sym = (item.get("trading_symbol") or item.get("symbol") or "").strip().upper()
            exch = (item.get("exchange") or "NSE").upper()
            if sym and _to_decimal(item.get("last_price") or item.get("ltp"), None) is None:
                needed_ltp_keys.append(f"{exch}_{sym}")
                if exch != "NSE":
                    needed_ltp_keys.append(f"NSE_{sym}")

        ltp_map = self._fetch_ltp_map(access_token, list(dict.fromkeys(needed_ltp_keys)))

        results: list[NormalizedHolding] = []
        for item in raw_items:
            qty = _to_decimal(item.get("quantity"), Decimal("0")) + _to_decimal(
                item.get("t1_quantity"), Decimal("0")
            )
            if qty <= 0:
                continue
            symbol = (item.get("trading_symbol") or item.get("symbol") or "").strip().upper()
            exchange = (item.get("exchange") or "NSE").upper()
            isin = (item.get("isin") or "").strip().upper()
            last_price = _to_decimal(item.get("last_price") or item.get("ltp"), None)
            if last_price is None:
                last_price = ltp_map.get(f"{exchange}_{symbol}") or ltp_map.get(f"NSE_{symbol}")
            results.append(
                NormalizedHolding(
                    isin=isin,
                    symbol=symbol,
                    exchange=exchange,
                    company=(item.get("company_name") or symbol).strip(),
                    sector=resolve_sector(isin=isin, symbol=symbol),
                    quantity=qty,
                    average_price=_to_decimal(item.get("average_price") or item.get("avg_price"), Decimal("0")),
                    last_price=last_price,
                    price_timestamp=now if last_price is not None else None,
                    asset_type="etf" if symbol.endswith("BEES") else "equity",
                    source="holding",
                )
            )
        return results

    def fetch_positions(self, access_token: str) -> list[NormalizedHolding]:
        now = timezone.now()
        payload = self._request_with_backoff(
            "GET",
            f"{self.BASE_URL}/positions/user",
            headers=self._headers(access_token),
        )
        raw_items = payload.get("payload") or payload.get("positions") or payload.get("data") or []
        if isinstance(raw_items, dict):
            raw_items = raw_items.get("positions") or []
        results: list[NormalizedHolding] = []
        for item in raw_items:
            qty = _to_decimal(item.get("quantity") or item.get("net_quantity"), Decimal("0"))
            if qty == 0:
                continue
            symbol = (item.get("trading_symbol") or item.get("symbol") or "").strip().upper()
            last_price = _to_decimal(item.get("last_price") or item.get("ltp"), None)
            results.append(
                NormalizedHolding(
                    isin=(item.get("isin") or "").strip().upper(),
                    symbol=symbol,
                    exchange=(item.get("exchange") or "NSE").upper(),
                    company=symbol,
                    sector=resolve_sector(symbol=symbol),
                    quantity=qty,
                    average_price=_to_decimal(item.get("net_price") or item.get("average_price"), Decimal("0")),
                    last_price=last_price,
                    price_timestamp=now if last_price is not None else None,
                    asset_type="equity",
                    source="position",
                )
            )
        return results

    def disconnect(self, access_token: str) -> bool:
        # Groww tokens expire daily; clearing local encrypted token revokes access on our server
        return True
