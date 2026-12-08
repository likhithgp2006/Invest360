"""
Fernet symmetric encryption helpers for broker OAuth tokens at rest.
Never logs tokens.
"""
import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    raw_key = getattr(settings, "BROKER_TOKEN_ENCRYPTION_KEY", "").strip()
    if raw_key and not raw_key.startswith("replace-with"):
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception as exc:
            raise ValueError("Invalid BROKER_TOKEN_ENCRYPTION_KEY format; expected 32-byte urlsafe base64.") from exc

    # Fallback derivation for local dev/testing when dedicated key is omitted
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    derived_key = base64.urlsafe_b64encode(digest)
    return Fernet(derived_key)


def encrypt_token(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_token(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""
