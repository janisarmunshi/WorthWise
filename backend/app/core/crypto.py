"""Envelope encryption for sensitive fields (vault secrets, bank account numbers, shadow amounts).

Pattern:

* A **master key (KEK)** is loaded from ``WW_MASTER_KEY`` (base64, 32 bytes). In production this
  would come from a cloud KMS or an age/libsodium key file on the VPS.
* Each household has its own randomly generated **data key (DEK)**. The DEK is stored *wrapped*
  (encrypted with the KEK) on the ``household`` row. Rotating the KEK only re-wraps DEKs; it never
  re-encrypts every row.
* Field values are encrypted with the household DEK using AES-256-GCM. Ciphertext layout is
  ``nonce(12) || ciphertext || tag`` returned base64-encoded.

This module is intentionally dependency-light (``cryptography`` only) and side-effect free so it
can be unit tested without a database.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings

NONCE_BYTES = 12
KEY_BYTES = 32


class CryptoError(RuntimeError):
    pass


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"))


def _load_master_key() -> bytes:
    if not settings.master_key:
        raise CryptoError(
            "WW_MASTER_KEY is not set. Generate one with: "
            'python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"'
        )
    key = _b64d(settings.master_key)
    if len(key) != KEY_BYTES:
        raise CryptoError(f"WW_MASTER_KEY must decode to {KEY_BYTES} bytes, got {len(key)}")
    return key


def derive_key(label: bytes) -> bytes:
    """A purpose-bound 32-byte key: HMAC-SHA256 of ``label`` keyed with the master key."""
    return hmac.new(_load_master_key(), label, hashlib.sha256).digest()


def generate_dek() -> bytes:
    """Generate a fresh 32-byte household data key."""
    return os.urandom(KEY_BYTES)


def _aesgcm_encrypt(key: bytes, plaintext: bytes, aad: bytes | None = None) -> str:
    nonce = os.urandom(NONCE_BYTES)
    ct = AESGCM(key).encrypt(nonce, plaintext, aad)
    return _b64e(nonce + ct)


def _aesgcm_decrypt(key: bytes, blob: str, aad: bytes | None = None) -> bytes:
    raw = _b64d(blob)
    nonce, ct = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
    return AESGCM(key).decrypt(nonce, ct, aad)


# --- DEK wrapping (KEK ⇄ DEK) ---------------------------------------------------------------


def wrap_dek(dek: bytes) -> str:
    """Encrypt a household DEK with the master key for storage."""
    return _aesgcm_encrypt(_load_master_key(), dek)


def unwrap_dek(wrapped: str) -> bytes:
    """Recover a household DEK from its wrapped form."""
    return _aesgcm_decrypt(_load_master_key(), wrapped)


# --- Field encryption (DEK ⇄ field) ---------------------------------------------------------


def encrypt_field(dek: bytes, plaintext: str, *, aad: str | None = None) -> str:
    aad_bytes = aad.encode("utf-8") if aad else None
    return _aesgcm_encrypt(dek, plaintext.encode("utf-8"), aad_bytes)


def decrypt_field(dek: bytes, blob: str, *, aad: str | None = None) -> str:
    aad_bytes = aad.encode("utf-8") if aad else None
    return _aesgcm_decrypt(dek, blob, aad_bytes).decode("utf-8")
