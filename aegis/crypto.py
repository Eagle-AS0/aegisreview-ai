"""Encryption at rest for user-owned AI provider API keys (BYOK).

Threat model
------------
A user's provider API key is a bearer credential that costs them real money.
It must never be recoverable from a database dump, a log line, an API response
or the browser. This module is the single place where such a key is turned
into ciphertext and back.

Design decisions (deliberate, and documented because they are load-bearing):

* **Fernet** (AES-128-CBC + HMAC-SHA256, authenticated) from the ``cryptography``
  package. We never roll our own cipher.
* **The encryption secret lives in the server environment**, never in the
  database or the repository — that is the whole point of encrypting at rest:

  1. ``USER_KEY_ENCRYPTION_KEY`` — a urlsafe-base64 32-byte Fernet key, used
     directly. This is the recommended production setting.
  2. otherwise, if ``SECRET_KEY`` is explicitly set in the environment, a
     purpose-bound key is derived from it with HKDF-SHA256. Domain separation
     (``info``) guarantees this key is unrelated to the JWT signing key even
     though they share input material.
  3. otherwise **encryption is reported as unavailable** and every write path
     refuses to store a key. We do *not* fall back to plaintext and we do not
     fall back to an ephemeral key that would silently destroy stored keys on
     restart — the API answers 503 explaining exactly what infrastructure is
     required instead.

* **Fail closed.** :func:`encrypt_secret` raises rather than returning
  plaintext. There is no code path in this project that persists a raw key.
"""

from __future__ import annotations

import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import settings

log = logging.getLogger("aegis.crypto")

# Domain separation for the derived key. Bumping this string invalidates every
# stored ciphertext, so it is versioned and must stay stable.
_HKDF_INFO = b"aegisreview.user-ai-provider-key.v1"

ENV_VAR = "USER_KEY_ENCRYPTION_KEY"


class EncryptionUnavailable(RuntimeError):
    """No usable encryption secret is configured — key storage is refused."""


def _derive_from_secret_key(secret: str) -> bytes:
    """Derive a Fernet key from the application SECRET_KEY via HKDF-SHA256."""
    hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_HKDF_INFO)
    return base64.urlsafe_b64encode(hkdf.derive(secret.encode("utf-8")))


_fernet: Fernet | None = None
_reason: str = ""


def _resolve() -> Fernet:
    """Return the configured Fernet, or raise EncryptionUnavailable."""
    global _fernet, _reason
    if _fernet is not None:
        return _fernet

    explicit = (settings.USER_KEY_ENCRYPTION_KEY or "").strip()
    if explicit:
        try:
            _fernet = Fernet(explicit.encode("ascii"))
            _reason = ""
            return _fernet
        except (ValueError, TypeError) as exc:
            # Never echo the configured value — it is itself a secret.
            _reason = (
                f"{ENV_VAR} is set but is not a valid Fernet key "
                "(expected urlsafe base64 of exactly 32 bytes)."
            )
            log.error("invalid %s configured: %s", ENV_VAR, type(exc).__name__)
            raise EncryptionUnavailable(_reason) from None

    # Fall back to a key derived from an *explicitly configured* SECRET_KEY.
    # We deliberately do not derive from an auto-generated ephemeral key: it
    # would make stored keys unreadable after the next restart.
    env_secret = (settings.SECRET_KEY or "").strip()
    if env_secret:
        _fernet = Fernet(_derive_from_secret_key(env_secret))
        _reason = ""
        return _fernet

    _reason = (
        f"User API key storage is unavailable: set {ENV_VAR} (recommended) or "
        "SECRET_KEY in the server environment. Keys are never stored unencrypted."
    )
    raise EncryptionUnavailable(_reason)


def reset_cache() -> None:
    """Drop the cached cipher (used by tests that change settings)."""
    global _fernet, _reason
    _fernet = None
    _reason = ""


def encryption_available() -> bool:
    """True when a usable encryption secret is configured."""
    try:
        _resolve()
        return True
    except EncryptionUnavailable:
        return False


def unavailable_reason() -> str:
    """Human-readable explanation of why key storage is unavailable."""
    try:
        _resolve()
        return ""
    except EncryptionUnavailable as exc:
        return str(exc)


def new_key() -> str:
    """Generate a fresh Fernet key — used by the setup docs/CLI helper."""
    return Fernet.generate_key().decode("ascii")


# --------------------------------------------------------------------------- #
# seal / open
# --------------------------------------------------------------------------- #
def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret. Raises EncryptionUnavailable rather than store plaintext."""
    if not isinstance(plaintext, str) or not plaintext:
        raise ValueError("nothing to encrypt")
    return _resolve().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    """Decrypt a stored secret. Raises EncryptionUnavailable on a bad/absent key."""
    if not token:
        raise ValueError("nothing to decrypt")
    try:
        return _resolve().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        # Wrong/rotated encryption key, or tampered ciphertext. The message must
        # never contain the ciphertext or any key material.
        raise EncryptionUnavailable(
            "Stored API key could not be decrypted — the server encryption key "
            "has changed. Please re-enter your API key."
        ) from None


# --------------------------------------------------------------------------- #
# display helpers — safe to return to the browser
# --------------------------------------------------------------------------- #
def mask_key(key: str) -> str:
    """A display-safe mask: ``sk-…ABCD``. Never reversible, never the full key."""
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "•" * len(k)
    head = k[:3] if len(k) > 12 else ""
    return f"{head}{'•' * 8}{k[-4:]}"


def key_tail(key: str) -> str:
    """Last 4 characters, stored separately so masking needs no decryption."""
    k = (key or "").strip()
    return k[-4:] if len(k) >= 4 else ""


def fingerprint(key: str) -> str:
    """SHA-256 of the key — detects 'same key re-saved' without storing plaintext.

    Salted with the server encryption secret so a stolen database cannot be
    used to confirm a guessed key via rainbow table.
    """
    k = (key or "").strip()
    try:
        salt = _derive_from_secret_key(settings.SECRET_KEY or "") if not settings.USER_KEY_ENCRYPTION_KEY \
            else (settings.USER_KEY_ENCRYPTION_KEY or "").encode("ascii")
    except Exception:  # pragma: no cover - defensive
        salt = b"aegis"
    return hashlib.sha256(salt + k.encode("utf-8")).hexdigest()


def looks_like_secret(value: str) -> bool:
    """Heuristic used by log redaction: does this string look like a credential?"""
    if not isinstance(value, str):
        return False
    v = value.strip()
    if len(v) < 12 or " " in v:
        return False
    prefixes = ("sk-", "sk_", "gsk_", "xai-", "hf_", "r8_", "AIza", "Bearer ")
    if v.startswith(prefixes):
        return True
    # long, high-entropy-ish single token
    return len(v) >= 24 and any(c.isdigit() for c in v) and any(c.isalpha() for c in v)
