"""
Secrets at rest: AES-256-GCM with versioned keys.

Stored format:  "v2:" + base64url(nonce[12] || ciphertext || tag[16])
The version prefix names the key (ENCRYPTION_KEY_V2). Values without a
version prefix are legacy Fernet tokens (AES-128-CBC + HMAC) written before
this module existed; they are still readable with ENCRYPTION_KEY and are
re-encrypted to v2 by the accounts migration (and on every later write).

A 256-bit symmetric key keeps ~128-bit security against Grover, which is
why this is the post-quantum choice for data at rest.
"""

from __future__ import annotations

import base64
import binascii
import logging
import os

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings

logger = logging.getLogger(__name__)

CURRENT_VERSION = "v2"
_PREFIX = CURRENT_VERSION + ":"
_AAD = b"maketabs:secret:v2"


class DecryptionError(Exception):
    """A stored secret could not be decrypted (wrong key, tampered, or garbage)."""


def _b64decode_key(raw: str, name: str) -> bytes:
    try:
        padded = raw.strip() + "=" * (-len(raw.strip()) % 4)
        key = base64.urlsafe_b64decode(padded.replace("+", "-").replace("/", "_"))
    except (binascii.Error, ValueError) as e:
        raise RuntimeError(f"{name} is not valid base64") from e
    if len(key) != 32:
        raise RuntimeError(f"{name} must decode to exactly 32 bytes (got {len(key)})")
    return key


def _load_v2_key() -> bytes:
    if settings.encryption_key_v2:
        return _b64decode_key(settings.encryption_key_v2, "ENCRYPTION_KEY_V2")
    if settings.is_dev:
        logger.warning(
            "ENCRYPTION_KEY_V2 not set: using an ephemeral development key; "
            "encrypted values will not survive a restart"
        )
        return os.urandom(32)
    raise RuntimeError("ENCRYPTION_KEY_V2 is required outside development")


_aesgcm = AESGCM(_load_v2_key())
_fernet = Fernet(settings.encryption_key.encode()) if settings.encryption_key else None


def is_current(value: str | None) -> bool:
    return value is None or value.startswith(_PREFIX)


def encrypt(value: str) -> str:
    nonce = os.urandom(12)
    ct = _aesgcm.encrypt(nonce, value.encode("utf-8"), _AAD)
    return _PREFIX + base64.urlsafe_b64encode(nonce + ct).decode("ascii").rstrip("=")


def decrypt(value: str) -> str:
    if value.startswith(_PREFIX):
        body = value[len(_PREFIX):]
        try:
            raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
            return _aesgcm.decrypt(raw[:12], raw[12:], _AAD).decode("utf-8")
        except (InvalidTag, binascii.Error, ValueError) as e:
            raise DecryptionError("v2 value failed to decrypt") from e
    # Legacy Fernet token (no version prefix).
    if _fernet is None:
        raise DecryptionError("legacy value found but ENCRYPTION_KEY is not set")
    try:
        return _fernet.decrypt(value.encode()).decode("utf-8")
    except InvalidToken as e:
        raise DecryptionError("legacy value failed to decrypt") from e


def reencrypt(value: str | None) -> str | None:
    """Return `value` in the current format (no-op if it already is)."""
    if value is None or is_current(value):
        return value
    return encrypt(decrypt(value))
