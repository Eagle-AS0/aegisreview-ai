"""BYOK service layer — the only code that touches a user's raw AI API key.

Every rule the product promises about key handling is enforced here, in one
place, so no endpoint can accidentally bypass it:

* plaintext keys are encrypted immediately and **never stored**;
* decryption happens only inside :func:`credentials_for_user`, for the owning
  user, immediately before a provider call;
* :func:`public_config` is the single shape returned to a browser, and it is
  structurally impossible for it to contain a key;
* :func:`sanitize` strips anything credential-shaped out of a string before it
  can reach a log line, an error message or a ticket.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from . import crypto
from . import providers as registry
from .ai import ProviderCredentials
from .db import AIConnectionTest, User, UserAIProviderConfig

# Anything that looks like a credential is redacted from free text before it is
# logged or shown to staff. Provider errors have been known to echo the key.
_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._\-]{8,}"),
    re.compile(r"\b(?:sk-or|sk|gsk|xai|hf|r8)[-_][A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)\b(api[_-]?key|apikey|token|secret|authorization)\b\s*[:=]\s*\S+"),
    re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"),   # long opaque tokens
]
REDACTED = "[redacted]"


def sanitize(text: str | None, limit: int = 500) -> str:
    """Remove anything credential-shaped from a string."""
    if not text:
        return ""
    out = str(text)
    for pat in _SECRET_PATTERNS:
        out = pat.sub(lambda _m: REDACTED, out)
    return out[:limit]


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


# --------------------------------------------------------------------------- #
# read
# --------------------------------------------------------------------------- #
def get_config(db: Session, user_id: str) -> UserAIProviderConfig | None:
    return (
        db.query(UserAIProviderConfig)
        .filter(UserAIProviderConfig.user_id == user_id)
        .first()
    )


def public_config(cfg: UserAIProviderConfig | None) -> dict[str, Any]:
    """The ONLY provider-configuration shape returned to a browser.

    Built field by field on purpose — a ``__dict__`` dump would eventually leak
    ``encrypted_api_key``.
    """
    if cfg is None:
        return {
            "configured": False,
            "provider": None,
            "provider_label": None,
            "model": None,
            "custom_base_url": None,
            "key_mask": None,
            "key_tail": None,
            "is_enabled": False,
            "status": None,
            "status_label": "Not configured",
            "error_category": None,
            "last_tested_at": None,
            "last_success_at": None,
            "created_at": None,
            "updated_at": None,
        }
    spec = registry.PROVIDERS.get(cfg.provider)
    status = cfg.last_test_status
    return {
        "configured": True,
        "provider": cfg.provider,
        "provider_label": spec.label if spec else cfg.provider,
        "model": cfg.model,
        # a custom endpoint is the user's own input and is safe to show back
        "custom_base_url": cfg.custom_base_url,
        "key_mask": cfg.key_mask or ("••••" + (cfg.key_tail or "")),
        "key_tail": cfg.key_tail,
        "is_enabled": bool(cfg.is_enabled),
        "status": status,
        "status_label": registry.STATUS_LABELS.get(status or "", "Not tested"),
        "error_category": cfg.last_error_category,
        "last_tested_at": _iso(cfg.last_tested_at),
        "last_success_at": _iso(cfg.last_success_at),
        "created_at": _iso(cfg.created_at),
        "updated_at": _iso(cfg.updated_at),
    }


# --------------------------------------------------------------------------- #
# write
# --------------------------------------------------------------------------- #
def validate_configuration(
    provider: str, model: str, custom_base_url: str | None
) -> registry.ProviderSpec:
    """Validate the non-secret parts of a configuration. Raises ProviderConfigError."""
    spec = registry.get_provider(provider)
    registry.resolve_base_url(provider, custom_base_url)  # scheme + SSRF checks
    if spec.requires_model and not (model or "").strip():
        raise registry.ProviderConfigError("A model must be selected for this provider.")
    if model and len(model.strip()) > 128:
        raise registry.ProviderConfigError("Model name is too long.")
    return spec


def save_config(
    db: Session,
    user: User,
    *,
    provider: str,
    api_key: str | None,
    model: str,
    custom_base_url: str | None = None,
    is_enabled: bool = True,
) -> UserAIProviderConfig:
    """Create or replace the user's provider configuration.

    ``api_key`` may be None when the user changes only the model/provider on an
    existing configuration — the stored key is kept. Raises
    :class:`crypto.EncryptionUnavailable` rather than ever storing plaintext.
    """
    spec = validate_configuration(provider, model, custom_base_url)
    cfg = get_config(db, user.id)

    if not crypto.encryption_available():
        raise crypto.EncryptionUnavailable(crypto.unavailable_reason())

    if cfg is None and not (api_key or "").strip():
        raise registry.ProviderConfigError("An API key is required for a new configuration.")

    if cfg is None:
        cfg = UserAIProviderConfig(
            user_id=user.id, provider=spec.id,
            encrypted_api_key="", model=(model or "").strip(),
        )
        db.add(cfg)

    cfg.provider = spec.id
    cfg.model = (model or "").strip()
    cfg.custom_base_url = (
        (custom_base_url or "").strip() or None if spec.supports_custom_base else None
    )
    cfg.is_enabled = bool(is_enabled)

    if (api_key or "").strip():
        key = api_key.strip()
        cfg.encrypted_api_key = crypto.encrypt_secret(key)   # fail-closed
        cfg.key_tail = crypto.key_tail(key)
        cfg.key_mask = crypto.mask_key(key)
        cfg.key_fingerprint = crypto.fingerprint(key)
        # a new key invalidates the previous connection result
        cfg.last_test_status = None
        cfg.last_error_category = None
        cfg.last_tested_at = None
        cfg.last_success_at = None
    elif not cfg.encrypted_api_key:
        raise registry.ProviderConfigError("An API key is required.")

    cfg.updated_at = datetime.now(timezone.utc)
    db.flush()
    return cfg


def delete_config(db: Session, user: User) -> bool:
    cfg = get_config(db, user.id)
    if cfg is None:
        return False
    db.delete(cfg)
    db.flush()
    return True


# --------------------------------------------------------------------------- #
# the single decryption point
# --------------------------------------------------------------------------- #
def credentials_for_user(db: Session, user: User) -> ProviderCredentials:
    """Decrypt and return the user's own credentials for one provider call.

    Raises :class:`AIUnavailable` with an actionable message for every failure
    mode. The decrypted key is returned to the caller and never persisted,
    logged or serialized.
    """
    from .ai import AIUnavailable

    cfg = get_config(db, user.id)
    if cfg is None or not cfg.encrypted_api_key:
        raise AIUnavailable(
            "No AI provider is configured for your account. Add your own API key in "
            "Settings -> AI Provider to enable AI-assisted reviews - rule-based scanning "
            "keeps working without one."
        )
    if not cfg.is_enabled:
        raise AIUnavailable(
            "AI-assisted reviews are disabled in your AI provider configuration. "
            "Enable them in Settings -> AI Provider."
        )
    try:
        key = crypto.decrypt_secret(cfg.encrypted_api_key)
    except crypto.EncryptionUnavailable as exc:
        raise AIUnavailable(str(exc)) from None
    spec = registry.PROVIDERS.get(cfg.provider)
    return ProviderCredentials(
        provider=cfg.provider,
        api_key=key,
        model=cfg.model,
        base_url=cfg.custom_base_url or (spec.base_url if spec else ""),
    )


# --------------------------------------------------------------------------- #
# connection-test bookkeeping (sanitized by construction)
# --------------------------------------------------------------------------- #
def record_test(
    db: Session,
    user: User,
    *,
    provider: str,
    model: str,
    result: registry.ConnectionResult,
    trigger: str = "manual",
    update_config: bool = True,
) -> AIConnectionTest:
    """Store a sanitized test result and refresh the cached config status."""
    now = datetime.now(timezone.utc)
    row = AIConnectionTest(
        user_id=user.id,
        provider=provider,
        model=(model or "")[:128],
        status=result.status,
        error_category=result.error_category,
        http_status=result.http_status,
        latency_ms=result.latency_ms,
        model_available=result.model_available,
        trigger=trigger,
        created_at=now,
    )
    db.add(row)

    if update_config:
        cfg = get_config(db, user.id)
        if cfg is not None:
            cfg.last_test_status = result.status
            cfg.last_error_category = result.error_category
            cfg.last_tested_at = now
            if result.status == registry.CONNECTED:
                cfg.last_success_at = now
    db.flush()
    return row


def sanitized_test_history(db: Session, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    """Troubleshooting history. Contains no key material by construction."""
    rows = (
        db.query(AIConnectionTest)
        .filter(AIConnectionTest.user_id == user_id)
        .order_by(AIConnectionTest.created_at.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        spec = registry.PROVIDERS.get(r.provider)
        out.append({
            "id": r.id,
            "provider": r.provider,
            "provider_label": spec.label if spec else r.provider,
            "model": r.model,
            "status": r.status,
            "status_label": registry.STATUS_LABELS.get(r.status, r.status),
            "error_category": r.error_category,
            "http_status": r.http_status,
            "latency_ms": r.latency_ms,
            "model_available": r.model_available,
            "trigger": r.trigger,
            "created_at": _iso(r.created_at),
        })
    return out
