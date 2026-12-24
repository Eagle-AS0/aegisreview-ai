"""AI provider registry + real connection testing (BYOK).

Scope — and why it is deliberately narrow
-----------------------------------------
``aegis/ai.py`` speaks **one** wire protocol: an OpenAI-compatible
``POST {base_url}/chat/completions`` with ``Authorization: Bearer <key>``,
reading ``choices[0].message.content``. Every provider listed here genuinely
implements that protocol, so "supported" means *this code can actually talk to
it* — not that the vendor exists.

**Not supported on purpose:** Anthropic's native API (``/v1/messages`` with an
``x-api-key`` header) and Google's native Gemini API (``:generateContent`` with
a ``key=`` query parameter) use different request and response shapes. Claiming
support for them without implementing and testing those protocols would be a
lie in a security product. Anthropic and Google *models* remain reachable
through OpenRouter, which does speak the OpenAI protocol.

Connection testing is real
--------------------------
:func:`test_connection` performs an actual authenticated request against the
provider's ``GET /models`` endpoint. "Connected" is returned **only** when the
provider answered 2xx. Nothing is simulated.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .config import settings

# --------------------------------------------------------------------------- #
# connection statuses — the exact vocabulary the UI and tickets use
# --------------------------------------------------------------------------- #
CONNECTED = "connected"
INVALID_KEY = "invalid_api_key"
INSUFFICIENT_PERMISSIONS = "insufficient_permissions"
MODEL_NOT_AVAILABLE = "model_not_available"
PROVIDER_UNAVAILABLE = "provider_unavailable"
CONFIGURATION_ERROR = "configuration_error"

STATUS_LABELS = {
    CONNECTED: "Connected",
    INVALID_KEY: "Invalid API Key",
    INSUFFICIENT_PERMISSIONS: "Insufficient Permissions",
    MODEL_NOT_AVAILABLE: "Model Not Available",
    PROVIDER_UNAVAILABLE: "Provider Unavailable",
    CONFIGURATION_ERROR: "Configuration Error",
}

# Categories that are safe to show to Developers and Support. They describe the
# *class* of failure, never the credential or the provider's raw response.
ERROR_CATEGORIES = {
    INVALID_KEY, INSUFFICIENT_PERMISSIONS, MODEL_NOT_AVAILABLE,
    PROVIDER_UNAVAILABLE, CONFIGURATION_ERROR,
}


class ProviderConfigError(ValueError):
    """The provider configuration itself is invalid (never contains the key)."""


@dataclass(frozen=True)
class ProviderSpec:
    """A provider this backend can genuinely talk to."""

    id: str
    label: str
    base_url: str
    models: tuple[str, ...]
    key_hint: str                 # what the key looks like, for the UI only
    key_prefix: str               # expected prefix, "" when the vendor has none
    docs_url: str
    supports_custom_base: bool = False
    requires_model: bool = True
    help_text: str = ""

    def public_dict(self) -> dict[str, Any]:
        """Browser-safe description — contains no secrets and no env values."""
        return {
            "id": self.id,
            "label": self.label,
            "base_url": self.base_url,
            "models": list(self.models),
            "key_hint": self.key_hint,
            "docs_url": self.docs_url,
            "supports_custom_base": self.supports_custom_base,
            "requires_model": self.requires_model,
            "help_text": self.help_text,
            "protocol": "openai-chat-completions",
        }


# --------------------------------------------------------------------------- #
# the registry
# --------------------------------------------------------------------------- #
PROVIDERS: dict[str, ProviderSpec] = {
    "openai": ProviderSpec(
        id="openai",
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        models=("gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"),
        key_hint="sk-… (starts with sk-)",
        key_prefix="sk-",
        docs_url="https://platform.openai.com/api-keys",
        help_text=(
            "Create a key at platform.openai.com → API keys. Your OpenAI account "
            "is billed directly by OpenAI for the tokens used."
        ),
    ),
    "openrouter": ProviderSpec(
        id="openrouter",
        label="OpenRouter",
        base_url="https://openrouter.ai/api/v1",
        models=(
            "openai/gpt-4o-mini",
            "anthropic/claude-3.5-sonnet",
            "google/gemini-flash-1.5",
            "meta-llama/llama-3.1-70b-instruct",
        ),
        key_hint="sk-or-… (starts with sk-or-)",
        key_prefix="sk-or-",
        docs_url="https://openrouter.ai/keys",
        help_text=(
            "OpenRouter is an OpenAI-compatible router: one key reaches many "
            "vendors' models, including Anthropic and Google models. Usage is "
            "billed to your OpenRouter credit balance."
        ),
    ),
    "groq": ProviderSpec(
        id="groq",
        label="Groq",
        base_url="https://api.groq.com/openai/v1",
        models=("llama-3.3-70b-versatile", "llama-3.1-8b-instant", "mixtral-8x7b-32768"),
        key_hint="gsk_… (starts with gsk_)",
        key_prefix="gsk_",
        docs_url="https://console.groq.com/keys",
        help_text="Create a key in the Groq console. Groq bills your own Groq account.",
    ),
    "mistral": ProviderSpec(
        id="mistral",
        label="Mistral AI",
        base_url="https://api.mistral.ai/v1",
        models=("mistral-small-latest", "mistral-large-latest", "codestral-latest"),
        key_hint="a 32-character Mistral API key",
        key_prefix="",
        docs_url="https://console.mistral.ai/api-keys",
        help_text="Create a key in the Mistral console. Mistral bills your own account.",
    ),
    "together": ProviderSpec(
        id="together",
        label="Together AI",
        base_url="https://api.together.xyz/v1",
        models=(
            "meta-llama/Llama-3.3-70B-Instruct-Turbo",
            "Qwen/Qwen2.5-72B-Instruct-Turbo",
            "mistralai/Mixtral-8x7B-Instruct-v0.1",
        ),
        key_hint="a Together API key",
        key_prefix="",
        docs_url="https://api.together.ai/settings/api-keys",
        help_text="Create a key in Together AI settings. Together bills your own account.",
    ),
    "custom": ProviderSpec(
        id="custom",
        label="Custom (OpenAI-compatible)",
        base_url="",
        models=(),
        key_hint="the API key issued by your endpoint",
        key_prefix="",
        docs_url="",
        supports_custom_base=True,
        help_text=(
            "Any endpoint that implements the OpenAI chat-completions protocol "
            "(POST {base}/chat/completions and GET {base}/models with Bearer "
            "authentication). The URL must be public HTTPS — private, loopback "
            "and link-local addresses are rejected for your protection."
        ),
    ),
}

SUPPORTED_PROVIDER_IDS: tuple[str, ...] = tuple(PROVIDERS)


def get_provider(provider_id: str) -> ProviderSpec:
    spec = PROVIDERS.get((provider_id or "").strip().lower())
    if spec is None:
        raise ProviderConfigError(
            "Unsupported provider. Supported providers: "
            + ", ".join(p.label for p in PROVIDERS.values())
        )
    return spec


def public_provider_list() -> list[dict[str, Any]]:
    return [p.public_dict() for p in PROVIDERS.values()]


# --------------------------------------------------------------------------- #
# endpoint validation — SSRF is the real risk in "custom base URL"
# --------------------------------------------------------------------------- #
def _is_public_host(host: str) -> bool:
    """Reject loopback / private / link-local / reserved destinations."""
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError, OSError):
        # Unresolvable host: treat as not-public. The user gets a clear
        # configuration error rather than the server making a blind request.
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return False
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return False
        # IPv4-mapped IPv6 (::ffff:127.0.0.1) must not smuggle loopback in
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            m = ip.ipv4_mapped
            if m.is_private or m.is_loopback or m.is_link_local or m.is_reserved:
                return False
    return True


def validate_base_url(raw: str) -> str:
    """Validate a user-supplied provider endpoint. Returns the normalised URL.

    Raises ProviderConfigError with a message that never echoes the key.
    """
    url = (raw or "").strip().rstrip("/")
    if not url:
        raise ProviderConfigError("A base URL is required for a custom provider.")
    parsed = urlparse(url)
    if parsed.scheme not in ("https",):
        raise ProviderConfigError("The endpoint must use https:// (plain http is rejected).")
    if not parsed.hostname:
        raise ProviderConfigError("The endpoint URL has no host.")
    if parsed.username or parsed.password:
        raise ProviderConfigError("The endpoint URL must not contain credentials.")
    if parsed.query or parsed.fragment:
        raise ProviderConfigError("The endpoint URL must not contain a query string or fragment.")
    host = parsed.hostname
    # an IP literal must itself be public; a name must resolve only to public IPs
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        literal = False
    if literal and not _is_public_host(host):
        raise ProviderConfigError(
            "That address is private, loopback or link-local and cannot be used."
        )
    if not literal:
        if host.lower() in ("localhost", "localhost.localdomain"):
            raise ProviderConfigError("localhost cannot be used as a provider endpoint.")
        if not _is_public_host(host):
            raise ProviderConfigError(
                "The endpoint host could not be resolved to a public address. "
                "Use a public https:// URL."
            )
    return url


def resolve_base_url(provider_id: str, custom_base_url: str | None) -> str:
    """The effective endpoint for a provider configuration."""
    spec = get_provider(provider_id)
    if spec.supports_custom_base:
        return validate_base_url(custom_base_url or "")
    if custom_base_url and custom_base_url.strip():
        # Non-custom providers ignore a supplied URL rather than silently
        # sending the user's key to an arbitrary host.
        raise ProviderConfigError(
            f"{spec.label} uses a fixed endpoint; a custom URL is not accepted for it."
        )
    return spec.base_url


# --------------------------------------------------------------------------- #
# real connection test
# --------------------------------------------------------------------------- #
@dataclass
class ConnectionResult:
    status: str
    message: str
    model_available: bool | None = None
    models_found: int = 0
    latency_ms: int | None = None
    http_status: int | None = None
    # sanitized detail for the Developer/Support dashboards
    error_category: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def public_dict(self) -> dict[str, Any]:
        """Browser payload. Never contains the key or raw provider output."""
        return {
            "status": self.status,
            "label": STATUS_LABELS.get(self.status, self.status),
            "message": self.message,
            "model_available": self.model_available,
            "models_found": self.models_found,
            "latency_ms": self.latency_ms,
            "http_status": self.http_status,
            "error_category": self.error_category,
            "checked_at": _now_iso(),
        }


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _classify_http(status_code: int) -> tuple[str, str]:
    """Map a provider HTTP status to our status vocabulary + safe message."""
    if status_code == 401:
        return INVALID_KEY, "The provider rejected this API key (HTTP 401). Check that the key is correct and still active."
    if status_code == 403:
        return INSUFFICIENT_PERMISSIONS, "The provider refused this request (HTTP 403). The key is valid but lacks permission, or the account has no access to this model."
    if status_code == 402:
        return INSUFFICIENT_PERMISSIONS, "The provider reports insufficient credit or quota (HTTP 402) on your provider account."
    if status_code == 404:
        return CONFIGURATION_ERROR, "The endpoint responded but has no /models route (HTTP 404). Check the base URL — it usually needs to end in /v1."
    if status_code == 429:
        return PROVIDER_UNAVAILABLE, "The provider is rate limiting requests (HTTP 429). Try again shortly."
    if 500 <= status_code < 600:
        return PROVIDER_UNAVAILABLE, f"The provider reported a server error (HTTP {status_code}). This is on the provider's side."
    return CONFIGURATION_ERROR, f"The provider returned an unexpected response (HTTP {status_code})."


def test_connection(
    provider_id: str,
    api_key: str,
    model: str | None = None,
    custom_base_url: str | None = None,
    timeout: int | None = None,
) -> ConnectionResult:
    """Authenticate against the provider for real and report what happened.

    Performs ``GET {base_url}/models`` with ``Authorization: Bearer <key>``.
    The key is used in the request header only — it is never logged, never
    included in a returned message and never stored by this function.
    """
    timeout = timeout or settings.AI_TIMEOUT_SECONDS

    try:
        spec = get_provider(provider_id)
    except ProviderConfigError as exc:
        return ConnectionResult(CONFIGURATION_ERROR, str(exc), error_category=CONFIGURATION_ERROR)

    if not (api_key or "").strip():
        return ConnectionResult(
            CONFIGURATION_ERROR, "No API key was provided.", error_category=CONFIGURATION_ERROR
        )

    try:
        base = resolve_base_url(provider_id, custom_base_url)
    except ProviderConfigError as exc:
        return ConnectionResult(CONFIGURATION_ERROR, str(exc), error_category=CONFIGURATION_ERROR)

    url = base.rstrip("/") + "/models"
    req = Request(url, headers={
        "Authorization": "Bearer " + api_key.strip(),
        "Accept": "application/json",
        "User-Agent": f"AegisReview/{settings.VERSION}",
    }, method="GET")

    started = time.monotonic()
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            http_status = getattr(resp, "status", 200) or 200
    except HTTPError as exc:
        latency = int((time.monotonic() - started) * 1000)
        status, message = _classify_http(int(exc.code))
        return ConnectionResult(status, message, http_status=int(exc.code),
                                latency_ms=latency, error_category=status)
    except (URLError, TimeoutError, socket.timeout, OSError):
        latency = int((time.monotonic() - started) * 1000)
        return ConnectionResult(
            PROVIDER_UNAVAILABLE,
            f"{spec.label} could not be reached within {timeout}s. "
            "Check the endpoint URL and your network, then try again.",
            latency_ms=latency, error_category=PROVIDER_UNAVAILABLE,
        )

    latency = int((time.monotonic() - started) * 1000)

    # A 2xx proves reachability AND authentication. Now check the model.
    models: list[str] = []
    try:
        decoded = json.loads(raw)
        data = decoded.get("data") if isinstance(decoded, dict) else None
        if isinstance(data, list):
            models = [str(m.get("id")) for m in data if isinstance(m, dict) and m.get("id")]
    except (json.JSONDecodeError, TypeError, AttributeError):
        # Some OpenAI-compatible gateways return a non-standard /models body.
        # Authentication already succeeded, so this is not a failure.
        models = []

    wanted = (model or "").strip()
    if wanted and models:
        if wanted not in models:
            # tolerate vendors that prefix/namespace model ids
            alt = [m for m in models if m.endswith("/" + wanted) or m.split(":")[0] == wanted]
            if not alt:
                return ConnectionResult(
                    MODEL_NOT_AVAILABLE,
                    f"Authenticated successfully, but the model '{wanted}' is not "
                    f"available to this key on {spec.label}. Choose one of the models "
                    "your account can use.",
                    model_available=False, models_found=len(models),
                    latency_ms=latency, http_status=http_status,
                    error_category=MODEL_NOT_AVAILABLE,
                    extra={"sample_models": models[:8]},
                )
        return ConnectionResult(
            CONNECTED,
            f"Connected to {spec.label}. Authenticated and '{wanted}' is available.",
            model_available=True, models_found=len(models),
            latency_ms=latency, http_status=http_status,
        )

    if wanted and not models:
        # Auth worked but the endpoint did not enumerate models; say so honestly
        # instead of asserting the model exists.
        return ConnectionResult(
            CONNECTED,
            f"Connected to {spec.label}. Authentication succeeded. This endpoint "
            "did not enumerate models, so model availability could not be verified.",
            model_available=None, models_found=0,
            latency_ms=latency, http_status=http_status,
        )

    return ConnectionResult(
        CONNECTED,
        f"Connected to {spec.label}. Authentication succeeded.",
        model_available=None, models_found=len(models),
        latency_ms=latency, http_status=http_status,
        extra={"sample_models": models[:8]} if models else {},
    )
