"""
PriceProvider abstraction for Practice, Strategy Lab, and Learn examples.
The rest of the app never knows which implementation is active.
Strictly refuses any request for data after `as_of_date` in Replay mode.
"""
from abc import ABC, abstractmethod
from typing import Any, Optional

from django.conf import settings

from .historical_loader import load_historical_bars, load_symbols_catalog


class FutureDataRefusedError(ValueError):
    """Raised when a caller requests market data after the simulated date."""


class PriceProvider(ABC):
    source_label: str = ""

    @abstractmethod
    def getQuote(self, symbol: str, as_of_date: Optional[str] = None) -> dict[str, Any]:
        pass

    @abstractmethod
    def getCandles(
        self,
        symbol: str,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        as_of_date: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        pass

    @abstractmethod
    def searchSymbols(self, query: str = "") -> list[dict[str, Any]]:
        pass


class HistoricalProvider(PriceProvider):
    source_label = "Historical replay"

    def getQuote(self, symbol: str, as_of_date: Optional[str] = None) -> dict[str, Any]:
        loaded = load_historical_bars(symbol)
        bars = loaded["bars"]
        if not bars:
            raise ValueError(f"No bars available for {symbol}.")

        if as_of_date:
            eligible = [b for b in bars if b["date"] <= as_of_date]
            if not eligible:
                raise FutureDataRefusedError(
                    f"No historical data on or before {as_of_date} for {symbol}."
                )
            bar = eligible[-1]
            idx = bars.index(bar)
        else:
            bar = bars[-1]
            idx = len(bars) - 1

        prev_close = bars[idx - 1]["close"] if idx > 0 else bar["open"]
        change = round(bar["close"] - prev_close, 2)
        change_pct = round((change / prev_close) * 100.0, 2) if prev_close else 0.0

        return {
            "symbol": loaded["symbol"],
            "price": bar["close"],
            "open": bar["open"],
            "high": bar["high"],
            "low": bar["low"],
            "close": bar["close"],
            "volume": bar["volume"],
            "change": change,
            "change_pct": change_pct,
            "as_of": bar["date"],
            "source": "SYNTHETIC DEMO DATA" if loaded["is_synthetic"] else self.source_label,
            "is_synthetic": loaded["is_synthetic"],
        }

    def getCandles(
        self,
        symbol: str,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        as_of_date: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        if as_of_date and date_to and date_to > as_of_date:
            raise FutureDataRefusedError(
                f"Refused future data request: date_to ({date_to}) is after simulated date ({as_of_date})."
            )
        loaded = load_historical_bars(symbol)
        bars = loaded["bars"]
        if as_of_date:
            bars = [b for b in bars if b["date"] <= as_of_date]
        if date_from:
            bars = [b for b in bars if b["date"] >= date_from]
        if date_to:
            bars = [b for b in bars if b["date"] <= date_to]
        return bars

    def searchSymbols(self, query: str = "") -> list[dict[str, Any]]:
        catalog = load_symbols_catalog()
        q = (query or "").strip().lower()
        if not q:
            return catalog
        return [
            s
            for s in catalog
            if q in s["symbol"].lower() or q in s["name"].lower() or q in s["exchange"].lower()
        ]


class EndOfDayProvider(HistoricalProvider):
    source_label = "End of day"


class BrokerQuoteProvider(PriceProvider):
    """
    Stub behind ENABLE_BROKER_QUOTES=False feature flag.
    TODO: Use a user's own connected broker OAuth token for their own quotes.
    """

    source_label = "Live"

    def _ensure_enabled(self):
        if not getattr(settings, "ENABLE_BROKER_QUOTES", False):
            raise NotImplementedError(
                "BrokerQuoteProvider is disabled (ENABLE_BROKER_QUOTES=False)."
            )

    def getQuote(self, symbol: str, as_of_date: Optional[str] = None) -> dict[str, Any]:
        self._ensure_enabled()
        raise NotImplementedError("TODO: Implement per-user broker quote fetch.")

    def getCandles(
        self,
        symbol: str,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        as_of_date: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        self._ensure_enabled()
        raise NotImplementedError("TODO: Implement per-user broker candles fetch.")

    def searchSymbols(self, query: str = "") -> list[dict[str, Any]]:
        self._ensure_enabled()
        return []


def get_price_provider(mode: str = "historical") -> PriceProvider:
    if mode == "eod":
        return EndOfDayProvider()
    if mode == "broker":
        return BrokerQuoteProvider()
    return HistoricalProvider()
