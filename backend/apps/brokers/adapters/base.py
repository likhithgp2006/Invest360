"""
Abstract broker adapter interface and shared HTTP retry/backoff logic.
All broker adapters are strictly READ-ONLY (profile, holdings, positions, trades).
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import time
from typing import Any, Optional

import requests


class BrokerAPIError(Exception):
    """Readable error raised when a broker API call fails."""


class BrokerConfigError(BrokerAPIError):
    """Raised when required broker API credentials are not configured in .env."""


class BrokerTokenExpiredError(BrokerAPIError):
    """Raised when an access token is invalid or expired."""


@dataclass
class TokenExchangeResult:
    access_token: str
    refresh_token: str = ""
    expires_at: Optional[datetime] = None
    broker_user_id: str = ""


@dataclass
class BrokerProfile:
    broker_user_id: str
    user_name: str = ""
    email: str = ""


@dataclass
class NormalizedHolding:
    isin: str
    symbol: str
    exchange: str
    company: str
    sector: str
    quantity: Decimal
    average_price: Decimal
    last_price: Optional[Decimal]
    price_timestamp: Optional[datetime]
    asset_type: str = "equity"
    source: str = "holding"
    folio_number: str = ""
    mf_category: str = ""
    plan_type: str = ""
    amc: str = ""


@dataclass
class NormalizedTrade:
    trade_id: str
    symbol: str
    isin: str
    exchange: str
    company: str
    tx_type: str  # BUY / SELL
    quantity: Decimal
    price: Decimal
    executed_at: datetime


class BrokerAdapter(ABC):
    broker_code: str = ""
    broker_name: str = ""
    timeout_seconds: int = 15
    max_retries: int = 3

    def __init__(self, api_key: str = "", api_secret: str = ""):
        self.custom_api_key = (api_key or "").strip()
        self.custom_api_secret = (api_secret or "").strip()

    def _request_with_backoff(
        self,
        method: str,
        url: str,
        headers: Optional[dict[str, str]] = None,
        params: Optional[dict[str, Any]] = None,
        data: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Execute an HTTP request with exponential backoff on 429 and transient 5xx responses."""
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries):
            try:
                response = requests.request(
                    method=method,
                    url=url,
                    headers=headers,
                    params=params,
                    data=data,
                    json=json_body,
                    timeout=self.timeout_seconds,
                )
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.max_retries - 1:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise BrokerAPIError(f"Network error contacting {self.broker_name}: {exc}") from exc

            if response.status_code in (401, 403):
                raise BrokerTokenExpiredError(
                    f"{self.broker_name} session expired or unauthorized. Please reconnect."
                )

            if response.status_code == 429 or response.status_code >= 500:
                if attempt < self.max_retries - 1:
                    retry_after = response.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else 0.75 * (2**attempt)
                    time.sleep(min(delay, 5.0))
                    continue
                raise BrokerAPIError(
                    f"{self.broker_name} API temporarily unavailable (HTTP {response.status_code})."
                )

            try:
                payload = response.json()
            except ValueError as exc:
                raise BrokerAPIError(
                    f"{self.broker_name} returned non-JSON response (HTTP {response.status_code})."
                ) from exc

            if response.status_code >= 400:
                msg = (
                    payload.get("message")
                    or payload.get("error_description")
                    or payload.get("error")
                    or f"HTTP {response.status_code}"
                )
                raise BrokerAPIError(f"{self.broker_name} error: {msg}")

            return payload

        raise BrokerAPIError(f"{self.broker_name} request failed: {last_exc}")

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if backend API credentials are present in environment."""

    @abstractmethod
    def connect(self, state: str, redirect_uri: Optional[str] = None) -> str:
        """Return the broker's official OAuth login URL."""

    @abstractmethod
    def exchange_token(
        self, callback_params: dict[str, Any], redirect_uri: Optional[str] = None
    ) -> TokenExchangeResult:
        """Exchange callback authorization code/request_token for an access token."""

    @abstractmethod
    def fetch_profile(self, access_token: str) -> BrokerProfile:
        """Fetch read-only user profile from broker."""

    @abstractmethod
    def fetch_holdings(self, access_token: str) -> list[NormalizedHolding]:
        """Fetch read-only demat/long-term holdings."""

    @abstractmethod
    def fetch_positions(self, access_token: str) -> list[NormalizedHolding]:
        """Fetch read-only open positions."""

    def fetch_trades(self, access_token: str) -> list[NormalizedTrade]:
        """Optional read-only tradebook endpoint for confirmed timeline events."""
        return []

    @abstractmethod
    def disconnect(self, access_token: str) -> bool:
        """Revoke the broker token where supported."""
