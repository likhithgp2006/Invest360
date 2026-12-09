"""
Zerodha Kite Connect read-only adapter.
Calls ONLY read endpoints: profile, holdings, mf/holdings, positions, trades, and session logout.
"""
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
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


def _next_kite_expiry() -> datetime:
    """Kite Connect access tokens expire daily at 06:00 AM IST."""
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


class ZerodhaAdapter(BrokerAdapter):
    broker_code = "zerodha"
    broker_name = "Zerodha Kite"
    BASE_URL = "https://api.kite.trade"
    LOGIN_URL = "https://kite.trade/connect/login"

    @property
    def api_key(self) -> str:
        return self.custom_api_key or settings.ZERODHA_API_KEY

    @property
    def api_secret(self) -> str:
        return self.custom_api_secret or settings.ZERODHA_API_SECRET

    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_secret)

    def _headers(self, access_token: str) -> dict[str, str]:
        return {
            "X-Kite-Version": "3",
            "Authorization": f"token {self.api_key}:{access_token}",
        }

    def connect(self, state: str, redirect_uri: Optional[str] = None) -> str:
        if not self.is_configured():
            raise BrokerConfigError(
                "Zerodha Kite Connect is not configured. Add your personal API Key & Secret in Settings → My Broker API Keys, or configure platform keys in .env."
            )
        # Kite Connect preserves redirect_params as query parameters on redirect
        params = {
            "v": "3",
            "api_key": self.api_key,
            "redirect_params": urlencode({"state": state}),
        }
        return f"{self.LOGIN_URL}?{urlencode(params)}"

    def exchange_token(
        self, callback_params: dict[str, Any], redirect_uri: Optional[str] = None
    ) -> TokenExchangeResult:
        if not self.is_configured():
            raise BrokerConfigError("Zerodha Kite Connect credentials are missing.")
        request_token = (callback_params.get("request_token") or "").strip()
        if not request_token:
            raise BrokerAPIError("Missing request_token in Zerodha callback.")

        checksum_raw = f"{self.api_key}{request_token}{self.api_secret}"
        checksum = hashlib.sha256(checksum_raw.encode("utf-8")).hexdigest()

        payload = self._request_with_backoff(
            "POST",
            f"{self.BASE_URL}/session/token",
            headers={"X-Kite-Version": "3"},
            data={
                "api_key": self.api_key,
                "request_token": request_token,
                "checksum": checksum,
            },
        )
        data = payload.get("data") or {}
        access_token = data.get("access_token", "")
        if not access_token:
            raise BrokerAPIError("Zerodha did not return an access token.")
        return TokenExchangeResult(
            access_token=access_token,
            refresh_token=data.get("refresh_token", ""),
            expires_at=_next_kite_expiry(),
            broker_user_id=data.get("user_id", ""),
        )

    def _check_kite_error(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("status") == "error":
            err_type = payload.get("error_type", "")
            msg = payload.get("message", "Zerodha API error")
            if err_type == "TokenException":
                raise BrokerTokenExpiredError(msg)
            raise BrokerAPIError(msg)
        return payload

    def fetch_profile(self, access_token: str) -> BrokerProfile:
        payload = self._check_kite_error(
            self._request_with_backoff(
                "GET",
                f"{self.BASE_URL}/user/profile",
                headers=self._headers(access_token),
            )
        )
        data = payload.get("data") or {}
        return BrokerProfile(
            broker_user_id=data.get("user_id", ""),
            user_name=data.get("user_name", ""),
            email=data.get("email", ""),
        )

    def fetch_holdings(self, access_token: str) -> list[NormalizedHolding]:
        now = timezone.now()
        results: list[NormalizedHolding] = []

        eq_payload = self._check_kite_error(
            self._request_with_backoff(
                "GET",
                f"{self.BASE_URL}/portfolio/holdings",
                headers=self._headers(access_token),
            )
        )
        for item in eq_payload.get("data") or []:
            qty = _to_decimal(item.get("quantity"), Decimal("0")) + _to_decimal(
                item.get("t1_quantity"), Decimal("0")
            )
            if qty <= 0:
                continue
            symbol = (item.get("tradingsymbol") or "").strip().upper()
            isin = (item.get("isin") or "").strip().upper()
            last_price = _to_decimal(item.get("last_price"), None)
            results.append(
                NormalizedHolding(
                    isin=isin,
                    symbol=symbol,
                    exchange=(item.get("exchange") or "NSE").upper(),
                    company=symbol,
                    sector=resolve_sector(isin=isin, symbol=symbol),
                    quantity=qty,
                    average_price=_to_decimal(item.get("average_price"), Decimal("0")),
                    last_price=last_price,
                    price_timestamp=now if last_price is not None else None,
                    asset_type="etf" if symbol.endswith("BEES") else "equity",
                    source="holding",
                )
            )

        # Also attempt read-only Mutual Fund holdings if enabled on the Kite app
        try:
            mf_payload = self._request_with_backoff(
                "GET",
                f"{self.BASE_URL}/mf/holdings",
                headers=self._headers(access_token),
            )
            for item in mf_payload.get("data") or []:
                qty = _to_decimal(item.get("quantity"), Decimal("0"))
                if qty <= 0:
                    continue
                fund_name = (item.get("fund") or item.get("tradingsymbol") or "Mutual Fund").strip()
                symbol = (item.get("tradingsymbol") or fund_name[:24]).strip().upper()
                last_price = _to_decimal(item.get("last_price"), None)
                results.append(
                    NormalizedHolding(
                        isin=(item.get("isin") or "").strip().upper(),
                        symbol=symbol,
                        exchange="MF",
                        company=fund_name,
                        sector="Mutual Fund",
                        quantity=qty,
                        average_price=_to_decimal(item.get("average_price"), Decimal("0")),
                        last_price=last_price,
                        price_timestamp=now if last_price is not None else None,
                        asset_type="mutual_fund",
                        source="holding",
                        folio_number=str(item.get("folio") or ""),
                        mf_category="Equity",
                        plan_type="Direct" if "DIRECT" in fund_name.upper() else "",
                    )
                )
        except BrokerTokenExpiredError:
            raise
        except BrokerAPIError:
            pass

        return results

    def fetch_positions(self, access_token: str) -> list[NormalizedHolding]:
        now = timezone.now()
        payload = self._check_kite_error(
            self._request_with_backoff(
                "GET",
                f"{self.BASE_URL}/portfolio/positions",
                headers=self._headers(access_token),
            )
        )
        net_positions = (payload.get("data") or {}).get("net") or []
        results: list[NormalizedHolding] = []
        for item in net_positions:
            qty = _to_decimal(item.get("quantity"), Decimal("0"))
            if qty == 0:
                continue
            symbol = (item.get("tradingsymbol") or "").strip().upper()
            last_price = _to_decimal(item.get("last_price"), None)
            results.append(
                NormalizedHolding(
                    isin="",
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
            payload = self._check_kite_error(
                self._request_with_backoff(
                    "GET",
                    f"{self.BASE_URL}/trades",
                    headers=self._headers(access_token),
                )
            )
        except BrokerAPIError:
            return []
        trades: list[NormalizedTrade] = []
        for item in payload.get("data") or []:
            tx_type = (item.get("transaction_type") or "").upper()
            if tx_type not in ("BUY", "SELL"):
                continue
            ts_raw = item.get("fill_timestamp") or item.get("order_timestamp")
            try:
                executed_at = datetime.fromisoformat(str(ts_raw).replace(" ", "T"))
                if executed_at.tzinfo is None:
                    executed_at = executed_at.replace(tzinfo=IST)
            except Exception:
                executed_at = timezone.now()
            symbol = (item.get("tradingsymbol") or "").strip().upper()
            trades.append(
                NormalizedTrade(
                    trade_id=str(item.get("trade_id") or item.get("order_id") or ""),
                    symbol=symbol,
                    isin="",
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
        if not access_token or not self.is_configured():
            return True
        try:
            self._request_with_backoff(
                "DELETE",
                f"{self.BASE_URL}/session/token",
                headers={"X-Kite-Version": "3"},
                params={
                    "api_key": self.api_key,
                    "access_token": access_token,
                },
            )
        except BrokerAPIError:
            return False
        return True
