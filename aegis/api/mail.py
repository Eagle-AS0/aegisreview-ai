"""Outbound e-mail — optional and honest.

Two transports, first match wins:

* **Resend HTTP API** when ``RESEND_API_KEY`` is set — works on platforms
  that block raw outbound SMTP (Vercel serverless functions), needs only an
  HTTPS call.
* **Classic SMTP** (STARTTLS) when ``SMTP_HOST``/``SMTP_FROM`` are set.

When neither is configured every caller receives a clear "not configured"
answer instead of a fake success (see auth_email.py). No credentials or
tokens are ever logged here.
"""

from __future__ import annotations

from email.message import EmailMessage

import smtplib

import httpx

from ..config import settings

_RESEND_ENDPOINT = "https://api.resend.com/emails"


def mail_configured() -> bool:
    return settings.email_configured


def send_mail(to: str, subject: str, body: str, html: str | None = None) -> None:
    """Send one message via the configured transport. Raises on failure —
    callers surface the error rather than claiming the mail was sent.
    ``html`` (optional) adds an HTML alternative; plain ``body`` is always
    present so every client can read the message."""
    if settings.RESEND_API_KEY.strip():
        _send_resend(to, subject, body, html)
        return
    _send_smtp(to, subject, body, html)


def _send_resend(to: str, subject: str, body: str, html: str | None) -> None:
    from_addr = (settings.RESEND_FROM or settings.SMTP_FROM).strip()
    if not from_addr:
        raise RuntimeError("email sender address not configured (RESEND_FROM/SMTP_FROM)")
    payload: dict = {"from": from_addr, "to": [to], "subject": subject, "text": body}
    if html:
        payload["html"] = html
    resp = httpx.post(
        _RESEND_ENDPOINT,
        headers={"Authorization": f"Bearer {settings.RESEND_API_KEY.strip()}"},
        json=payload,
        timeout=15,
    )
    if resp.status_code >= 300:
        # honest failure, no provider internals beyond the status
        raise RuntimeError(f"email provider returned HTTP {resp.status_code}")


def _send_smtp(to: str, subject: str, body: str, html: str | None) -> None:
    if not settings.smtp_configured:
        raise RuntimeError("email service not configured")
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as srv:
        srv.ehlo()
        try:
            srv.starttls()
            srv.ehlo()
        except smtplib.SMTPException:
            pass  # server already speaks TLS (or local dev sink refuses STARTTLS)
        if settings.SMTP_USER:
            srv.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        srv.send_message(msg)
