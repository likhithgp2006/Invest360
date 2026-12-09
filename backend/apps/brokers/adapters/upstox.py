"""
Upstox API v2 read-only adapter (OAuth 2.0 authorization code flow).
Calls ONLY read endpoints: profile, long-term holdings, short-term positions, day trades, logout.
"""
from datetime import datetime, timedelta
from decimal import Decimal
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
    NormalizedTrade,
    TokenExchangeResult,
)

IST = ZoneInfo("Asia/Kolkata")


def _next_upstox_expiry() -> datetime:
    """Upstox tokens typically expire at 03:30 AM IST the following day."""
    now_ist = timezone.now().astimezone(IST)
    expiry_ist = now_ist.replace(hour=3, minute=30, second=0, microsecond=0)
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


class UpstoxAdapter(BrokerAdapter):
    broker_code = "upstox"
    broker_name = "Upstox"
    BASE_URL = "https://api.upstox.com/v2"

    @property
    def client_id(self) -> str:
        return self.custom_api_key or settings.UPSTOX_CLIENT_ID

    @property
    def client_secret(self) -> str:
        return self.custom_api_secret or settings.UPSTOX_CLIENT_SECRET

    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def _headers(self, access_token: str) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
        }

    def connect(self, state: str, redirect_uri: Optional[str] = None) -> str:
        if not self.is_configured():
            raise BrokerConfigError(
                "Upstox API is not configured. Add your API Key & Secret in Settings → My Broker API Keys, or configure platform keys in .env."
            )
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": redirect_uri or settings.UPSTOX_REDIRECT_URI,
            "state": state,
        }
        return f"{self.BASE_URL}/login/authorization/dialog?{urlencode(params)}"

    def exchange_token(
        self, callback_params: dict[str, Any], redirect_uri: Optional[str] = None
    ) -> TokenExchangeResult:
        if not self.is_configured():
            raise BrokerConfigError("Upstox API credentials are missing.")
        code = (callback_params.get("code") or "").strip()
        if not code:
            raise BrokerAPIError("Missing authorization code in Upstox callback.")

        payload = self._request_with_backoff(
            "POST",
            f"{self.BASE_URL}/login/authorization/token",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": redirect_uri or settings.UPSTOX_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        access_token = payload.get("access_token", "")
        if not access_token:
            raise BrokerAPIError("Upstox did not return an access token.")
        return TokenExchangeResult(
            access_token=access_token,
            refresh_token="",
            expires_at=_next_upstox_expiry(),
            broker_user_id=payload.get("user_id", ""),
        )

    def fetch_profile(self, access_token: str) -> BrokerProfile:
        payload = self._request_with_backoff(
            "GET",
            f"{self.BASE_URL}/user/profile",
            headers=self._headers(access_token),
        )
        data = payload.get("data") or {}
        return BrokerProfile(
            broker_user_id=data.get("user_id", ""),
            user_name=data.get("user_name", ""),
            email=data.get("email", ""),
        )

    def fetch_holdings(self, access_token: str) -> list[NormalizedHolding]:
        now = timezone.now()
        payload = self._request_with_backoff(
            "GET",
            f"{self.BASE_URL}/portfolio/long-term-holdings",
            headers=self._headers(access_token),
        )
        results: list[NormalizedHolding] = []
        for item in payload.get("data") or []:
            qty = _to_decimal(item.get("quantity"), Decimal("0")) + _to_decimal(
                item.get("t1_quantity"), Decimal("0")
            )
            if qty <= 0:
                continue
            symbol = (item.get("trading_symbol") or item.get("tradingsymbol") or "").strip().upper()
            isin = (item.get("isin") or "").strip().upper()
            company = (item.get("company_name") or symbol).strip()
            last_price = _to_decimal(item.get("last_price"), None)
            results.append(
                NormalizedHolding(
                    isin=isin,
                    symbol=symbol,
                    exchange=(item.get("exchange") or "NSE").upper(),
                    company=company,
                    sector=resolve_sector(isin=isin, symbol=symbol),
                    quantity=qty,
                    average_price=_to_decimal(item.get("average_price"), Decimal("0")),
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
            f"{self.BASE_URL}/portfolio/short-term-positions",
            headers=self._headers(access_token),
        )
        results: list[NormalizedHolding] = []
        for item in payload.get("data") or []:
            qty = _to_decimal(item.get("quantity"), Decimal("0"))
            if qty == 0:
                continue
            symbol = (item.get("trading_symbol") or item.get("tradingsymbol") or "").strip().upper()
            last_price = _to_decimal(item.get("last_price"), None)
            results.append(
                NormalizedHolding(
                    isin=(item.get("isin") or "").strip().upper(),
                    symbol=symbol,
                    exchange=(item.get("exchange") or "NSE").upper(),
                    company=symbol,
                    sector=resolve_sector(symbol=symbol),
                    quantity=qty,
                    average_price=_to_decimal(item.get("average_price"), Decimal("0")),
                    last_price=last_price,
                    price_timestamp=now if last_price is not None else None,
                    asset_type="equity",
                    source="position",
                )
            )
        return results

    def fetch_trades(self, access_token: str) -> list[NormalizedTrade]:
        try:
            payload = self._request_with_backoff(
                "GET",
                f"{self.BASE_URL}/order/trades/get-trades-for-day",
                headers=self._headers(access_token),
            )
        except BrokerTokenExpiredError:
            raise
        except BrokerAPIError:
            return []
        trades: list[NormalizedTrade] = []
        for item in payload.get("data") or []:
            tx_type = (item.get("transaction_type") or "").upper()
            if tx_type not in ("BUY", "SELL"):
                continue
            ts_raw = item.get("exchange_timestamp") or item.get("order_timestamp")
            try:
                executed_at = datetime.fromisoformat(str(ts_raw).replace(" ", "T"))
                if executed_at.tzinfo is None:
                    executed_at = executed_at.replace(tzinfo=IST)
            except Exception:
                executed_at = timezone.now()
            symbol = (item.get("trading_symbol") or item.get("tradingsymbol") or "").strip().upper()
            trades.append(
                NormalizedTrade(
                    trade_id=str(item.get("trade_id") or item.get("order_id") or ""),
                    symbol=symbol,
                    isin=(item.get("isin") or "").strip().upper(),
                    exchange=(item.get("exchange") or "NSE").upper(),
                    company=symbol,
                    tx_type=tx_type,
                    quantity=_to_decimal(item.get("quantity"), Decimal("0")),
                    price=_to_decimal(item.get("average_price"), Decimal("0")),
                    executed_at=executed_at,
                )
            )
        return trades

    def disconnect(self, access_token: str) -> bool:
        if not access_token:
            return True
        try:
            self._request_with_backoff(
                "DELETE",
                f"{self.BASE_URL}/logout",
                headers=self._headers(access_token),
            )
        except BrokerAPIError:
            return False
        return True
