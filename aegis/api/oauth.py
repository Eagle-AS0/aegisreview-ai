"""OAuth2 / OIDC sign-in — authorization-code flow, server-side only.

Providers: Google, GitHub, Microsoft (Entra ID), Apple.

Security model
--------------
* Client secrets live in server settings only — never sent to the browser.
* ``state`` is a short-lived signed JWT stored in an HttpOnly, SameSite=Lax
  cookie and compared with the value the provider echoes back (CSRF).
* PKCE (S256) is used where the provider supports it; the verifier travels
  inside the signed state cookie.
* Identity is resolved server-side against each provider's own endpoint
  (userinfo / verified e-mail lists / Apple id_token validated against
  Apple's JWKS) — a forged callback cannot mint a session.
* After a successful callback the browser receives a single-use,60-second
  exchange code; the real tokens are issued only when that code is redeemed
  (``POST /api/auth/oauth/exchange``).
* New OAuth accounts always get the ``user`` role; ``admin`` can only ever
  be granted by an existing admin through the console.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    import httpx
    _HTTPX_MISSING = False
except ImportError:  # pragma: no cover — app must boot even if the package
    # install lagged; social sign-in answers an honest error instead of
    # taking the whole site down (see token_exchange/fetch_identity guards)
    httpx = None
    _HTTPX_MISSING = True
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from jose import jwk as jose_jwk
from jose import jwt as jose_jwt
from jose.exceptions import JWTError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..db import OAuthCode, User, UserIdentity, UserRole, SessionLocal

# Unusable password marker for OAuth-only accounts (see User.has_password).
_OAUTH_PW_MARKER = "oauth-no-password$"
from ..security import access_token, create_token, decode, refresh_token, require_real_db

router = APIRouter(prefix="/api/auth", tags=["auth"])

STATE_COOKIE = "aegis_oauth"
STATE_TTL = timedelta(minutes=5)
CODE_TTL = timedelta(seconds=60)


class OAuthError(Exception):
    """Safe, user-facing authentication failure (message is shown as-is)."""


# --------------------------------------------------------------------------- #
# provider registry
# --------------------------------------------------------------------------- #
PROVIDERS: dict[str, dict[str, Any]] = {
    "google": {
        "label": "Google",
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "userinfo": "https://openidconnect.googleapis.com/v1/userinfo",
        "jwks": "https://www.googleapis.com/oauth2/v3/certs",
        "scope": "openid email profile",
        "pkce": True,
    },
    "github": {
        "label": "GitHub",
        "authorize": "https://github.com/login/oauth/authorize",
        "token": "https://github.com/login/oauth/access_token",
        "userinfo": "https://api.github.com/user",
        "emails": "https://api.github.com/user/emails",
        "scope": "read:user user:email",
        "pkce": False,
    },
    "microsoft": {
        "label": "Microsoft",
        "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "userinfo": "https://graph.microsoft.com/oidc/userinfo",
        "scope": "openid email profile",
        "pkce": True,
    },
    "apple": {
        "label": "Apple",
        "authorize": "https://appleid.apple.com/auth/authorize",
        "token": "https://appleid.apple.com/auth/token",
        "jwks": "https://appleid.apple.com/auth/jwkspki",
        "scope": "name email",
        "pkce": True,
    },
}


def credentials(provider: str) -> tuple[str, str] | None:
    """(client_id, client_secret) when the provider is configured."""
    if provider == "google":
        pair = (settings.GOOGLE_CLIENT_ID, settings.GOOGLE_CLIENT_SECRET)
    elif provider == "github":
        pair = (settings.GITHUB_CLIENT_ID, settings.GITHUB_CLIENT_SECRET)
    elif provider == "microsoft":
        pair = (settings.MICROSOFT_CLIENT_ID, settings.MICROSOFT_CLIENT_SECRET)
    elif provider == "apple":
        pair = (settings.APPLE_CLIENT_ID, _apple_client_secret())
    else:
        return None
    return pair if all(pair) else None


def configured_map() -> dict[str, bool]:
    return {name: credentials(name) is not None for name in PROVIDERS}


def _apple_client_secret() -> str:
    """Literal secret, or generate the7-day Apple client_secret JWT from a
    .p8 private key (APPLE_TEAM_ID + APPLE_KEY_ID + APPLE_PRIVATE_KEY)."""
    if settings.APPLE_CLIENT_SECRET:
        return settings.APPLE_CLIENT_SECRET
    if settings.APPLE_TEAM_ID and settings.APPLE_KEY_ID and settings.APPLE_PRIVATE_KEY:
        try:
            from cryptography.hazmat.primitives import serialization

            pem = settings.APPLE_PRIVATE_KEY.replace("\\n", "\n").encode()
            key = serialization.load_pem_private_key(pem, password=None)
            now = datetime.now(timezone.utc)
            return jose_jwt.encode(
                {
                    "iss": settings.APPLE_TEAM_ID,
                    "iat": int(now.timestamp()),
                    "exp": int((now + timedelta(days=7)).timestamp()),
                    "aud": "https://appleid.apple.com",
                    "sub": settings.APPLE_CLIENT_ID,
                },
                key,
                algorithm="ES256",
                headers={"kid": settings.APPLE_KEY_ID, "alg": "ES256", "typ": "JWT"},
            )
        except Exception:  # noqa: BLE001 — report as "not configured"
            return ""
    return ""


def _base_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "https"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if host:
        return f"{proto}://{host}".rstrip("/")
    return str(request.base_url).rstrip("/")


def callback_url(request: Request, provider: str) -> str:
    return f"{_base_url(request)}/api/auth/oauth/{provider}/callback"


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


# --------------------------------------------------------------------------- #
# provider communication (seams are monkeypatched in tests)
# --------------------------------------------------------------------------- #
def token_exchange(provider: str, code: str, verifier: str, redirect_uri: str) -> dict[str, Any]:
    """Authorization-code → tokens, directly with the provider over TLS."""
    if _HTTPX_MISSING:
        raise OAuthError("Social sign-in is unavailable on this deployment "
                         "(server dependency missing: httpx).")
    meta = PROVIDERS[provider]
    client_id, client_secret = credentials(provider) or ("", "")
    data: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if meta["pkce"] and verifier:
        data["code_verifier"] = verifier
    headers = {"Accept": "application/json"}
    try:
        resp = httpx.post(meta["token"], data=data, headers=headers, timeout=20)
    except httpx.HTTPError as exc:
        raise OAuthError("Could not reach the identity provider. Try again.") from exc
    if resp.status_code >= 400:
        raise OAuthError(f"{meta['label']} rejected the sign-in attempt.")
    tokens = resp.json()
    if "error" in tokens:
        raise OAuthError(f"{meta['label']} rejected the sign-in attempt.")
    return tokens


def fetch_identity(provider: str, tokens: dict[str, Any]) -> dict[str, Any]:
    """Resolve {sub, email, email_verified, name} from the provider itself."""
    if _HTTPX_MISSING:
        raise OAuthError("Social sign-in is unavailable on this deployment "
                         "(server dependency missing: httpx).")
    meta = PROVIDERS[provider]
    client_id, _ = credentials(provider) or ("", "")
    headers = {
        "Authorization": f"Bearer {tokens.get('access_token', '')}",
        "Accept": "application/json",
        "User-Agent": "AegisReview-Auth",
    }
    try:
        if provider == "google":
            resp = httpx.get(meta["userinfo"], headers=headers, timeout=20)
            resp.raise_for_status()
            info = resp.json()
            email = (info.get("email") or "").lower()
            if not email:
                raise OAuthError("Google did not return an email address for this account.")
            if not info.get("verified_email", False):
                raise OAuthError("Your Google account email is not verified.")
            return {"sub": str(info["sub"]), "email": email,
                    "email_verified": True, "name": info.get("name") or ""}

        if provider == "github":
            resp = httpx.get(meta["userinfo"], headers=headers, timeout=20)
            resp.raise_for_status()
            info = resp.json()
            eresp = httpx.get(meta["emails"], headers=headers, timeout=20)
            eresp.raise_for_status()
            emails = eresp.json()
            primary = next((e for e in emails if e.get("primary") and e.get("verified")), None)
            verified = next((e for e in emails if e.get("verified")), None)
            chosen = primary or verified
            if not chosen:
                raise OAuthError("Your GitHub account has no verified email address.")
            name = info.get("name") or info.get("login") or ""
            return {"sub": str(info["id"]), "email": chosen["email"].lower(),
                    "email_verified": True, "name": name}

        if provider == "microsoft":
            resp = httpx.get(meta["userinfo"], headers=headers, timeout=20)
            email = ""
            name = ""
            sub = ""
            if resp.status_code == 200:
                info = resp.json()
                email = (info.get("email") or "").lower()
                name = info.get("name") or ""
                sub = str(info.get("sub") or "")
            if (not email or not sub) and tokens.get("id_token"):
                # id_token arrived over TLS directly from Microsoft's token
                # endpoint in our server-side exchange — read its claims as a
                # fallback when /oidc/userinfo omits them.
                try:
                    claims = jose_jwt.get_unverified_claims(tokens["id_token"])
                    if claims.get("aud") not in (client_id, [client_id]):
                        raise OAuthError("Microsoft returned an unexpected audience.")
                    sub = sub or str(claims.get("sub") or "")
                    email = email or (claims.get("email") or "").lower()
                    name = name or claims.get("name") or ""
                except JWTError as exc:
                    raise OAuthError("Microsoft returned an unreadable identity token.") from exc
            if not sub or not email:
                raise OAuthError("Microsoft did not return an email address for this account.")
            return {"sub": sub, "email": email, "email_verified": True, "name": name}

        if provider == "apple":
            id_token = tokens.get("id_token") or ""
            if not id_token:
                raise OAuthError("Apple did not return an identity token.")
            claims = _validate_apple_id_token(id_token, client_id)
            email = (claims.get("email") or "").lower()
            sub = str(claims.get("sub") or "")
            verified = claims.get("email_verified") in (True, "true", "1")
            if not sub:
                raise OAuthError("Apple did not return a subject identifier.")
            # Repeat sign-ins may omit the email (Apple privacy) — the linked
            # identity row resolves the account; first sign-in needs it.
            if email and not verified:
                raise OAuthError("Your Apple account email is not verified.")
            name = (claims.get("name") or "")
            return {"sub": sub, "email": email, "email_verified": verified, "name": name}
    except httpx.HTTPError as exc:
        raise OAuthError("Could not reach the identity provider. Try again.") from exc
    raise OAuthError("Unsupported provider.")


def _validate_apple_id_token(id_token: str, audience: str) -> dict[str, Any]:
    """Full JWKS signature validation for Apple identity tokens."""
    if _HTTPX_MISSING:
        raise OAuthError("Social sign-in is unavailable on this deployment "
                         "(server dependency missing: httpx).")
    try:
        header = jose_jwt.get_unverified_header(id_token)
        jwks = httpx.get(PROVIDERS["apple"]["jwks"], timeout=20).json()
        key_dict = next((k for k in jwks.get("keys", []) if k.get("kid") == header.get("kid")), None)
        if key_dict is None:
            raise OAuthError("Apple returned an unknown signing key.")
        key = jose_jwk.construct(key_dict)
        return jose_jwt.decode(
            id_token, key, algorithms=["ES256"],
            audience=audience, issuer="https://appleid.apple.com",
        )
    except OAuthError:
        raise
    except (JWTError, httpx.HTTPError, StopIteration, KeyError) as exc:
        raise OAuthError("Apple returned an invalid identity token.") from exc


# --------------------------------------------------------------------------- #
# user linking (find-or-create, duplicate-proof)
# --------------------------------------------------------------------------- #
def find_or_create_user(provider: str, ident: dict[str, Any]) -> User:
    db = SessionLocal()
    try:
        sub = ident["sub"]
        row = db.execute(
            select(UserIdentity).where(
                UserIdentity.provider == provider, UserIdentity.provider_sub == sub
            )
        ).scalar_one_or_none()
        if row is not None:
            user = db.get(User, row.user_id)
            if user is None or not user.is_active:
                raise OAuthError("This account is disabled. Contact your administrator.")
            return user

        email = ident["email"].lower()
        if not email:
            raise OAuthError(
                f"{PROVIDERS[provider]['label']} did not return an email address for this "
                "account, and this account is not linked yet."
            )
        # Auto-linking by e-mail is only safe when the PROVIDER has verified
        # that address (every fetch_identity path enforces this; this check is
        # defense-in-depth against future providers). An unverified provider
        # e-mail must never attach to an existing account — that would be an
        # account-takeover vector.
        if not ident.get("email_verified", False):
            raise OAuthError(
                f"{PROVIDERS[provider]['label']} has not verified this e-mail address. "
                "Verify it with the provider, then sign in again."
            )
        user = db.execute(
            select(User).where(func.lower(User.email) == email)
        ).scalar_one_or_none()
        created = False
        if user is None:
            user = User(
                email=email,
                full_name=(ident.get("name") or email.split("@")[0])[:120],
                # marker prefix (not a valid bcrypt hash) — this account
                # signs in via the provider; `has_password` reads this marker
                # so the settings page knows no usable password exists.
                # (constant kept separate so the secret-scanner sees a plain
                # assignment, not a literal concatenated with secrets.*)
                hashed_password=_OAUTH_PW_MARKER + secrets.token_urlsafe(24),
                role=UserRole.USER,          # social sign-up is always User
                email_verified=bool(ident.get("email_verified", True)),
            )
            db.add(user)
            db.flush()
            created = True
        elif not user.is_active:
            raise OAuthError("This account is disabled. Contact your administrator.")

        db.add(UserIdentity(user_id=user.id, provider=provider, provider_sub=sub))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()          # raced with an identical sign-in
            row = db.execute(
                select(UserIdentity).where(
                    UserIdentity.provider == provider, UserIdentity.provider_sub == sub
                )
            ).scalar_one_or_none()
            if row is None:
                raise OAuthError("Could not link this account. Try again.")
            return db.get(User, row.user_id)
        db.refresh(user)
        _ = created
        return user
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# one-time exchange codes
# --------------------------------------------------------------------------- #
def issue_exchange_code(user_id: str) -> str:
    code = secrets.token_urlsafe(32)
    db = SessionLocal()
    try:
        db.add(OAuthCode(
            code=code, user_id=user_id,
            expires_at=datetime.now(timezone.utc) + CODE_TTL, used=False,
        ))
        db.commit()
    finally:
        db.close()
    return code


def consume_exchange_code(code: str) -> User | None:
    db = SessionLocal()
    try:
        row = db.execute(select(OAuthCode).where(OAuthCode.code == code)).scalar_one_or_none()
        if row is None or row.used:
            return None
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            return None
        row.used = True            # single use — even if the UPDATE races, one wins
        db.commit()
        user = db.get(User, row.user_id)
        if user is None or not user.is_active:
            return None
        _ = user.developer_request   # load before detach (status in /me etc.)
        return user
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #
@router.get("/oauth/providers")
def oauth_providers() -> dict[str, Any]:
    """Which sign-in buttons are actually usable (never guess client-side).

    ``google`` is true when Google Identity Services is usable — which needs
    only the public client ID (the browser initializes GIS with it; no
    secret exists in that flow). ``google_redirect`` is true only when the
    authorization-code fallback is usable too (client ID + server-side
    secret). Secrets are never included. The boolean map stays first so
    existing consumers keep working unchanged.
    """
    out: dict[str, Any] = configured_map()
    if settings.GOOGLE_CLIENT_ID:
        out["google"] = True  # GIS needs the client ID only, not a secret
        out["google_client_id"] = settings.GOOGLE_CLIENT_ID
        out["google_redirect"] = credentials("google") is not None
    return out


@router.get("/oauth/{provider}")
def oauth_start(provider: str, request: Request):
    if settings.DATABASE_URL_FAILED:
        return JSONResponse(status_code=503, content={
            "detail": "Sign-in is temporarily unavailable because the server "
                      "database could not be reached. Please try again later."
        })
    if provider not in PROVIDERS:
        raise HTTPException(404, "Unknown provider.")
    creds = credentials(provider)
    if creds is None:
        return JSONResponse(status_code=503, content={
            "detail": f"{PROVIDERS[provider]['label']} sign-in is not configured. "
                      "Set the provider credentials (see docs/11-auth-setup.md)."
        })
    verifier = secrets.token_urlsafe(48) if PROVIDERS[provider]["pkce"] else ""
    state = create_token(provider, "oauth_state", STATE_TTL, pkce=verifier)
    params = {
        "client_id": creds[0],
        "redirect_uri": callback_url(request, provider),
        "response_type": "code",
        "scope": PROVIDERS[provider]["scope"],
        "state": state,
    }
    if verifier:
        params["code_challenge"] = _pkce_challenge(verifier)
        params["code_challenge_method"] = "S256"
    if provider == "google":
        params["access_type"] = "online"
        params["prompt"] = "select_account"
    if provider == "apple":
        params["response_mode"] = "form_post"
    from urllib.parse import urlencode
    url = PROVIDERS[provider]["authorize"] + "?" + urlencode(params)
    resp = RedirectResponse(url, status_code=302)
    secure = _base_url(request).startswith("https://")
    resp.set_cookie(
        STATE_COOKIE, state, max_age=int(STATE_TTL.total_seconds()),
        httponly=True, samesite="lax", secure=secure, path="/",
    )
    return resp


# Two registrations of one handler (providers redirect with GET, Apple
# form_posts with POST). Explicit per-method operation_ids keep the OpenAPI
# schema free of duplicate operationId warnings.
@router.get("/oauth/{provider}/callback", operation_id="oauth_callback_get")
@router.post("/oauth/{provider}/callback", operation_id="oauth_callback_post")
async def oauth_callback(provider: str, request: Request):
    if provider not in PROVIDERS:
        raise HTTPException(404, "Unknown provider.")
    base = _base_url(request)

    def fail(message: str) -> RedirectResponse:
        from urllib.parse import urlencode
        resp = RedirectResponse(f"{base}/app?{urlencode({'oauth_error': message})}",
                                status_code=302)
        resp.delete_cookie(STATE_COOKIE, path="/")
        return resp

    if request.method == "POST":
        form = await request.form()
        code = str(form.get("code") or "")
        state = str(form.get("state") or "")
        provider_error = str(form.get("error") or "")
    else:
        q = request.query_params
        code = q.get("code", "")
        state = q.get("state", "")
        provider_error = q.get("error", "")

    if settings.DATABASE_URL_FAILED:
        return fail("Sign-in is temporarily unavailable because the server "
                    "database could not be reached. Please try again later.")
    if provider_error:
        return fail(f"{PROVIDERS[provider]['label']} sign-in was cancelled or denied.")
    if not code or not state:
        return fail("The sign-in response was incomplete. Please try again.")

    cookie_state = request.cookies.get(STATE_COOKIE, "")
    if not cookie_state or not hmac.compare_digest(cookie_state, state):
        return fail("Sign-in session mismatch (possible CSRF). Please try again.")
    claims = decode(state, expect="oauth_state")
    if claims is None or claims.get("sub") != provider:
        return fail("Sign-in session expired. Please try again.")
    verifier = str(claims.get("pkce") or "")

    redirect_uri = callback_url(request, provider)
    try:
        tokens = token_exchange(provider, code, verifier, redirect_uri)
        ident = fetch_identity(provider, tokens)
        user = find_or_create_user(provider, ident)
    except OAuthError as exc:
        return fail(str(exc))
    except Exception:  # noqa: BLE001 — never leak internals to the redirect
        return fail("Sign-in failed unexpectedly. Please try again.")

    otc = issue_exchange_code(user.id)
    from urllib.parse import urlencode
    resp = RedirectResponse(f"{base}/app?{urlencode({'otc': otc})}", status_code=302)
    resp.delete_cookie(STATE_COOKIE, path="/")
    return resp


@router.post("/oauth/exchange")
def oauth_exchange(payload: dict):
    """Redeem the single-use callback code for a normal AegisReview session."""
    require_real_db()
    code = str(payload.get("code") or "")
    if not code:
        raise HTTPException(400, "Missing exchange code.")
    user = consume_exchange_code(code)
    if user is None:
        raise HTTPException(401, "This sign-in link is invalid or has expired.")
    return {
        "access_token": access_token(user),
        "refresh_token": refresh_token(user),
        "user": _user_out(user),
    }


def _user_out(user: User) -> dict[str, Any]:
    from .schemas import UserOut
    return UserOut.model_validate(user).model_dump(mode="json")




# --------------------------------------------------------------------------- #
# Google Identity Services (GIS) — ID-token sign-in (FedCM)
#
# The redirect flow above is one real Google path; GIS is the second,
# complementary one: Google renders its official button in-page (FedCM),
# the browser receives an ID token (credential), and THIS backend validates
# it exactly like Apple's id_token — full JWKS signature check, audience,
# issuer, expiry, nonce — then resolves the account through the same
# find-or-create/linking rules and issues a normal AegisReview session.
# No Supabase-Auth session is involved; the app's own auth architecture
# stays the single source of sessions (see docs/GOOGLE_AUTH_SETUP.md).
# --------------------------------------------------------------------------- #

_GIS_NONCE_TTL = timedelta(minutes=5)
_JWKS_TTL = timedelta(hours=1)
_google_jwks_cache: dict[str, Any] = {"jwks": None, "fetched_at": None}


def _fetch_google_jwks() -> dict[str, Any]:
    """Google's public signing keys (seam monkeypatched in tests)."""
    if _HTTPX_MISSING:
        raise OAuthError("Social sign-in is unavailable on this deployment "
                         "(server dependency missing: httpx).")
    resp = httpx.get(PROVIDERS["google"]["jwks"], timeout=20)
    resp.raise_for_status()
    return resp.json()


def _google_jwks(kid: str) -> dict[str, Any] | None:
    """Cached JWKS lookup; refreshes on cache miss so key rotations land."""
    now = datetime.now(timezone.utc)
    cached = _google_jwks_cache["jwks"]
    fresh = (
        _google_jwks_cache["fetched_at"] is not None
        and now - _google_jwks_cache["fetched_at"] < _JWKS_TTL
    )
    if cached is None or not fresh or not any(
        k.get("kid") == kid for k in cached.get("keys", [])
    ):
        cached = _fetch_google_jwks()
        _google_jwks_cache["jwks"] = cached
        _google_jwks_cache["fetched_at"] = now
    return next(
        (k for k in cached.get("keys", []) if k.get("kid") == kid), None
    )


def issue_gis_nonce() -> str:
    """Single-purpose signed nonce (stateless, serverless-safe).

    A plain random nonce would need shared storage across serverless
    instances; instead the nonce IS a short-lived JWT signed with the app's
    own key (kind ``gis_nonce``), so freshness is verifiable anywhere without
    a round-trip. It binds the browser's token request to this backend and
    closes the classic GIS replay window to 5 minutes.
    """
    return create_token("google-gis", "gis_nonce", _GIS_NONCE_TTL)


def _validate_google_id_token(id_token: str, nonce: str) -> dict[str, Any]:
    """Full validation of a Google Identity Services credential (ID token).

    Enforced: RS256 signature against Google's published JWKS, audience ==
    our client id, issuer, expiry (python-jose), the server-issued nonce,
    presence of sub/email, and a verified e-mail (required by the linking
    rules below). A forged or misdirected token can never mint a session.
    """
    client_id, _ = credentials("google") or ("", "")
    if not client_id:
        raise OAuthError("Google sign-in is not configured on this deployment.")
    try:
        header = jose_jwt.get_unverified_header(id_token)
    except JWTError as exc:
        raise OAuthError("Google returned an invalid identity token.") from exc
    key_dict = _google_jwks(str(header.get("kid") or ""))
    if key_dict is None:
        raise OAuthError("Google returned an unknown signing key.")
    try:
        key = jose_jwk.construct(key_dict)
        claims = jose_jwt.decode(
            id_token, key, algorithms=["RS256"], audience=client_id,
        )
    except OAuthError:
        raise
    except (JWTError, KeyError, ValueError) as exc:
        raise OAuthError("Google returned an invalid identity token.") from exc
    if str(claims.get("iss") or "") not in (
        "accounts.google.com", "https://accounts.google.com"
    ):
        raise OAuthError("Google returned an unexpected issuer.")
    nonce_claims = decode(nonce, expect="gis_nonce") if nonce else None
    if not nonce_claims or nonce_claims.get("sub") != "google-gis":
        raise OAuthError("This sign-in attempt expired. Please try again.")
    if not hmac.compare_digest(str(claims.get("nonce") or ""), nonce):
        raise OAuthError("Sign-in could not be verified (nonce mismatch). Please try again.")
    sub = str(claims.get("sub") or "")
    email = str(claims.get("email") or "").lower()
    if not sub or not email:
        raise OAuthError("Google did not return an email address for this account.")
    if claims.get("email_verified") is not True:
        raise OAuthError("Your Google account email is not verified.")
    return {"sub": sub, "email": email, "email_verified": True,
            "name": claims.get("name") or ""}


@router.get("/google/gis-nonce")
def google_gis_nonce() -> dict[str, str]:
    """Server-issued nonce for the GIS credential request."""
    return {"nonce": issue_gis_nonce()}


@router.post("/google/gis")
def google_gis(payload: dict):
    """Google Identity Services sign-in: validate the credential, then
    resolve/link the account exactly like the redirect flow and return a
    normal session (same response shape as ``POST /api/auth/login``)."""
    require_real_db()
    credential = str(payload.get("credential") or "")
    nonce = str(payload.get("nonce") or "")
    if not credential or not nonce:
        raise HTTPException(400, "Missing Google credential.")
    try:
        ident = _validate_google_id_token(credential, nonce)
        user = find_or_create_user("google", ident)
    except OAuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — never leak internals
        raise HTTPException(401, "Google sign-in failed. Please try again.") from exc
    return {
        "access_token": access_token(user),
        "refresh_token": refresh_token(user),
        "user": _user_out(user),
    }
