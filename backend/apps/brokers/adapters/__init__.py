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


def get_adapter(broker_code: str, api_key: str = "", api_secret: str = "") -> BrokerAdapter:
    cls = ADAPTER_REGISTRY.get(broker_code)
    if not cls:
        raise BrokerConfigError(f"Unsupported OAuth broker '{broker_code}'. Use CSV/CAS upload instead.")
    return cls(api_key=api_key, api_secret=api_secret)


def get_adapter_for_user(broker_code: str, user) -> tuple[BrokerAdapter, bool]:
    """
    Resolve broker adapter using the user's own encrypted Bring-Your-Own-Key (BYOK)
    credentials if configured, otherwise falling back to platform-level .env keys.
    Returns (adapter, used_byok).
    """
    from apps.brokers.models import UserBrokerCredential

    cred = None
    if user and getattr(user, "is_authenticated", False):
        cred = UserBrokerCredential.objects.filter(user=user, broker_code=broker_code).first()

    if cred:
        return get_adapter(broker_code, api_key=cred.get_api_key(), api_secret=cred.get_api_secret()), True
    return get_adapter(broker_code), False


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
    "get_adapter_for_user",
]
