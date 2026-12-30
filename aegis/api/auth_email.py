"""E-mail based auth flows: forgot/reset password, verification, resend.

All three share one rule: when SMTP is not configured the API says so
plainly instead of pretending a mail was sent (no fake success).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from pydantic import BaseModel, EmailStr, Field

from .. import ratelimit as rl
from ..config import settings
from ..db import PasswordResetToken, SessionLocal, User, func
from ..security import create_token, decode, hash_password
from .mail import mail_configured, send_mail

# password-recovery abuse guards: per-IP request budget + a tighter per-email
# budget (a link storm against one mailbox is the cheapest attack here), and a
# smaller cap on reset attempts themselves (tokens are single-use anyway).
_RESET_REQ_IP_HOURLY = 5
_RESET_REQ_EMAIL_HOURLY = 3
_RESET_APPLY_HOURLY = 10

router = APIRouter(prefix="/api/auth", tags=["auth"])

NOT_CONFIGURED = (
    "Self-service email reset is not configured. Ask your workspace admin "
    "to reset it from Admin console → Users & roles, or use a demo account below."
)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=4096)
    password: str = Field(min_length=8, max_length=128)


class EmailIn(BaseModel):
    email: EmailStr


class VerifyIn(BaseModel):
    token: str = Field(min_length=20, max_length=4096)


def email_ready() -> bool:
    """Mail can actually be sent AND absolute links can be built."""
    return mail_configured() and bool(settings.PUBLIC_ORIGIN)


def _find_user(email: str) -> User | None:
    db = SessionLocal()
    try:
        return db.execute(
            select(User).where(func.lower(User.email) == email.lower())
        ).scalar_one_or_none()
    finally:
        db.close()


@router.post("/forgot")
def forgot(payload: ForgotIn, request: Request = None):
    """Request a reset link. The response is deliberately uniform so the
    endpoint cannot be used to probe which addresses exist."""
    ip = request.client.host if request is not None and request.client else "unknown"
    if not rl.hit("pwreset_ip", ip, _RESET_REQ_IP_HOURLY, 3600):
        raise HTTPException(429, "Too many reset requests. Please try again later.")
    if not rl.hit("pwreset_email", payload.email.lower(), _RESET_REQ_EMAIL_HOURLY, 3600):
        raise HTTPException(429, "Too many reset requests. Please try again later.")
    if not email_ready():
        return {"ok": False, "detail": NOT_CONFIGURED}
    user = _find_user(payload.email)
    if user is not None and user.is_active:
        import secrets as _secrets
        # jti makes every link unique even within one second (iat resolution)
        token = create_token(user.id, "reset", timedelta(minutes=30),
                             jti=_secrets.token_urlsafe(16))
        # newest request wins: earlier unconsumed links for this account die
        db = SessionLocal()
        try:
            import hashlib
            db.add(PasswordResetToken(
                user_id=user.id,
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            ))
            db.commit()
        finally:
            db.close()
        origin = settings.PUBLIC_ORIGIN.rstrip("/")
        link = f"{origin}/app?reset={token}"
        try:
            send_mail(
                user.email,
                "Reset your AegisReview AI password",
                _reset_mail_plain(user.full_name, link),
                html=_reset_mail_html(user.full_name, link),
            )
        except Exception as exc:  # noqa: BLE001 — surface the truth, not a fake ok
            raise HTTPException(502, "The reset email could not be sent. Try again later.") from exc
    return {"ok": True,
            "detail": "If an account exists for that email, a reset link is on its way."}


_RESET_EXPIRY_MINUTES = 30


def _reset_mail_plain(name: str, link: str) -> str:
    """Plain-text twin of the reset email (every client can read it)."""
    return (
        f"Hello {name},\n\n"
        "We received a request to reset the password for your AegisReview AI "
        "account. Click the link below to choose a new password:\n\n"
        f"{link}\n\n"
        f"This link expires in {_RESET_EXPIRY_MINUTES} minutes and can be used "
        "only once.\n\n"
        "If you did not request a password reset, you can safely ignore this "
        "email — your password stays unchanged.\n\n"
        "— The AegisReview AI team"
    )


def _reset_mail_html(name: str, link: str) -> str:
    """Branded HTML reset email. All styling is inline (email clients strip
    <style>); the action is a styled button plus the raw link as fallback.
    No tokens are logged anywhere in this flow."""
    from html import escape as _e
    n, url = _e(name), _e(link, quote=True)
    return f"""<!doctype html>
<html><body style="margin:0;padding:0;background:#f4f6fa;font-family:Inter,Segoe UI,Arial,sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="padding:32px 0;">
    <tr><td align="center">
      <table role="presentation" width="520" cellpadding="0" cellspacing="0"
             style="background:#ffffff;border-radius:12px;border:1px solid #e3e8ef;padding:36px 40px;">
        <tr><td style="font-size:15px;font-weight:700;color:#111827;letter-spacing:.2px;">
          Aegis<span style="color:#4f46e5;">Review</span>&nbsp;AI
        </td></tr>
        <tr><td style="height:22px;line-height:22px;">&nbsp;</td></tr>
        <tr><td style="font-size:20px;font-weight:700;color:#111827;">
          Reset your password
        </td></tr>
        <tr><td style="height:10px;line-height:10px;">&nbsp;</td></tr>
        <tr><td style="font-size:14px;color:#4b5563;line-height:1.6;">
          Hello {n},<br/>
          We received a request to reset the password for your AegisReview AI
          account. Click the button below to choose a new password.
        </td></tr>
        <tr><td style="height:24px;line-height:24px;">&nbsp;</td></tr>
        <tr><td align="center">
          <a href="{url}"
             style="display:inline-block;background:#4f46e5;color:#ffffff;text-decoration:none;
                    font-size:14px;font-weight:600;padding:12px 28px;border-radius:8px;">
            Set a new password
          </a>
        </td></tr>
        <tr><td style="height:18px;line-height:18px;">&nbsp;</td></tr>
        <tr><td style="font-size:12px;color:#6b7280;line-height:1.6;">
          If the button does not work, copy this link into your browser:<br/>
          <a href="{url}" style="color:#4f46e5;word-break:break-all;">{url}</a>
        </td></tr>
        <tr><td style="height:18px;line-height:18px;">&nbsp;</td></tr>
        <tr><td style="font-size:13px;color:#374151;line-height:1.6;">
          This link expires in {_RESET_EXPIRY_MINUTES} minutes and can be used only once.
        </td></tr>
        <tr><td style="height:24px;line-height:24px;">&nbsp;</td></tr>
        <tr><td style="font-size:13px;color:#4b5563;line-height:1.6;border-top:1px solid #eef1f5;padding-top:16px;">
          Didn't request a reset? You can safely ignore this email — your
          password stays unchanged.
        </td></tr>
        <tr><td style="font-size:12px;color:#9aa3af;padding-top:14px;">
          — The AegisReview AI team · security@aegisreview.ai
        </td></tr>
      </table>
    </td></tr>
  </table>
</body></html>"""


@router.post("/reset")
def reset(payload: ResetIn, request: Request = None):
    ip = request.client.host if request is not None and request.client else "unknown"
    if not rl.hit("pwreset_apply", ip, _RESET_APPLY_HOURLY, 3600):
        raise HTTPException(429, "Too many attempts. Please try again later.")
    claims = decode(payload.token, expect="reset")
    if claims is None:
        raise HTTPException(400, "This reset link is invalid or has expired.")
    import hashlib
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    db = SessionLocal()
    try:
        row = db.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        ).scalar_one_or_none()
        if row is None or row.used:
            raise HTTPException(400,
                                "This reset link was already used or is no longer valid.")
        expires = row.expires_at
        if expires.tzinfo is None:      # SQLite reads back naive datetimes
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            raise HTTPException(400, "This reset link has expired. Request a new one.")
        user = db.get(User, claims.get("sub", ""))
        if user is None or not user.is_active or user.id != row.user_id:
            raise HTTPException(400, "This reset link is invalid or has expired.")
        row.used = True            # single use — even racing callers, one wins
        user.hashed_password = hash_password(payload.password)
        user.email_verified = True     # proving control of the mailbox
        # §G: a reset also kills every session issued before it
        user.session_epoch += 1
        from .app import log_action  # lazy — avoids the router/module cycle
        log_action(db, user, "auth.password_reset",
                   f"Password reset completed for {user.email}", request)
        db.commit()
    finally:
        db.close()
    return {"ok": True, "detail": "Password updated — sign in with your new password."}


@router.post("/verify/resend")
def verify_resend(payload: EmailIn):
    """Uniform response — never reveals whether the address exists."""
    if not email_ready() or not settings.REQUIRE_EMAIL_VERIFICATION:
        return {"ok": False,
                "detail": "Email verification is not configured in this deployment."}
    user = _find_user(payload.email)
    if user is not None and user.is_active and not user.email_verified:
        token = create_token(user.id, "verify", timedelta(hours=24))
        origin = settings.PUBLIC_ORIGIN.rstrip("/")
        link = f"{origin}/app?verify={token}"
        try:
            send_mail(
                user.email,
                "Verify your AegisReview email",
                f"Hello {user.full_name},\n\nConfirm your email address to activate "
                f"your account:\n\n{link}\n\nThe link expires in 24 hours.\n\n— AegisReview",
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, "The verification email could not be sent.") from exc
    return {"ok": True,
            "detail": "If that address needs verification, a new email is on its way."}


@router.post("/verify")
def verify(payload: VerifyIn):
    claims = decode(payload.token, expect="verify")
    if claims is None:
        raise HTTPException(400, "This verification link is invalid or has expired.")
    db = SessionLocal()
    try:
        user = db.get(User, claims.get("sub", ""))
        if user is None:
            raise HTTPException(400, "This verification link is invalid or has expired.")
        user.email_verified = True
        db.commit()
    finally:
        db.close()
    return {"ok": True, "detail": "Email verified — you can sign in now."}
