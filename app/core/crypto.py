"""Encryption for secrets stored in the database (bank tokens)."""

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def fernet_for(key: str) -> Fernet:
    """Build a Fernet from a key. Raises ValueError if the key is missing or malformed."""
    key = key.strip()
    if not key:
        raise ValueError("Set TOKEN_ENCRYPTION_KEY in .env (see .env.example).")
    return Fernet(key)


@lru_cache
def get_fernet() -> Fernet:
    """The app's Fernet, from TOKEN_ENCRYPTION_KEY."""
    return fernet_for(get_settings().token_encryption_key.get_secret_value())


def encrypt(value: str) -> str:
    """Encrypt and authenticate a secret for storage; returns URL-safe text."""
    return get_fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    """Decrypt a stored secret. Raises ValueError if it was altered or the key changed."""
    try:
        return get_fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Stored secret could not be decrypted; was the key changed?") from exc
