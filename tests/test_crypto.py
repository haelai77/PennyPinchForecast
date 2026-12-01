"""Our encryption wrapper: errors come out as ValueError and a missing key is caught early.

Fernet's own guarantees (randomised ciphertext, tamper detection) aren't retested here.
"""

import pytest
from cryptography.fernet import Fernet

from app.core.crypto import decrypt, encrypt, fernet_for


def test_stored_value_is_not_the_plaintext_and_decrypts_back():
    stored = encrypt("secret-token")
    assert stored != "secret-token"
    assert decrypt(stored) == "secret-token"


def test_undecryptable_value_raises_value_error():
    other_key = Fernet(Fernet.generate_key()).encrypt(b"secret-token").decode()
    with pytest.raises(ValueError, match="key"):
        decrypt(other_key)


@pytest.mark.parametrize("key", ["", "   "])
def test_missing_key_is_rejected(key):
    with pytest.raises(ValueError, match="TOKEN_ENCRYPTION_KEY"):
        fernet_for(key)
