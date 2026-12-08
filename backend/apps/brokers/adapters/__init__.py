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
from .groww import GrowwAdapter
from .upstox import UpstoxAdapter
from .zerodha import ZerodhaAdapter

ADAPTER_REGISTRY = {
    "zerodha": ZerodhaAdapter,
    "upstox": UpstoxAdapter,
    "groww": GrowwAdapter,
}


def get_adapter(broker_code: str) -> BrokerAdapter:
    cls = ADAPTER_REGISTRY.get(broker_code)
    if not cls:
        raise BrokerConfigError(f"Unsupported OAuth broker '{broker_code}'. Use CSV/Excel upload instead.")
    return cls()


__all__ = [
    "BrokerAdapter",
    "BrokerAPIError",
    "BrokerConfigError",
    "BrokerProfile",
    "BrokerTokenExpiredError",
    "NormalizedHolding",
    "NormalizedTrade",
    "TokenExchangeResult",
    "ZerodhaAdapter",
    "UpstoxAdapter",
    "GrowwAdapter",
    "get_adapter",
]
