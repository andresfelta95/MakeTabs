"""
Encryption of OAuth tokens stored in the database.

Kept as the import point used by spotify_client.py; the implementation
(AES-256-GCM "v2:" values, legacy Fernet reads) lives in app.services.crypto.
"""

from app.services.crypto import DecryptionError, decrypt, encrypt, is_current, reencrypt

__all__ = ["encrypt", "decrypt", "reencrypt", "is_current", "DecryptionError"]
