import pytest
from cryptography.fernet import Fernet

from app.services import crypto
from app.services.token_service import DecryptionError, decrypt, encrypt, reencrypt


def test_encrypt_is_versioned_aes_gcm_and_round_trips():
    value = encrypt("refresh-token-123")
    assert value.startswith("v2:")
    assert "refresh-token-123" not in value
    assert decrypt(value) == "refresh-token-123"
    # Random nonce: same plaintext, different ciphertext.
    assert encrypt("refresh-token-123") != value


def test_tampered_value_is_rejected():
    value = encrypt("secret")
    body = value[3:]
    flipped = body[:-2] + ("A" if body[-2] != "A" else "B") + body[-1]
    with pytest.raises(DecryptionError):
        decrypt("v2:" + flipped)


def test_legacy_fernet_values_still_decrypt_and_reencrypt_to_v2():
    from conftest import LEGACY_FERNET_KEY

    legacy = Fernet(LEGACY_FERNET_KEY.encode()).encrypt(b"old-refresh").decode()
    assert not crypto.is_current(legacy)
    assert decrypt(legacy) == "old-refresh"
    upgraded = reencrypt(legacy)
    assert upgraded.startswith("v2:") and decrypt(upgraded) == "old-refresh"
    assert reencrypt(upgraded) == upgraded
    assert reencrypt(None) is None


def test_legacy_value_with_wrong_key_raises():
    other = Fernet(Fernet.generate_key()).encrypt(b"x").decode()
    with pytest.raises(DecryptionError):
        decrypt(other)
