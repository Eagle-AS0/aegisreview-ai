"""Outbound e-mail (SMTP) — optional and honest.

When SMTP_HOST/SMTP_FROM are not configured every caller receives a clear
"not configured" answer instead of a pretend success, so the UI can tell
the truth (see docs/11-auth-setup.md).
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from ..config import settings


def mail_configured() -> bool:
    return settings.smtp_configured


def send_mail(to: str, subject: str, body: str) -> None:
    """Send one plain-text message. Raises on failure — callers surface
    the error rather than claiming the mail was sent."""
    if not mail_configured():
        raise RuntimeError("email service not configured")
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as srv:
        srv.ehlo()
        try:
            srv.starttls()
            srv.ehlo()
        except smtplib.SMTPException:
            pass  # server already speaks TLS
        if settings.SMTP_USER:
            srv.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        srv.send_message(msg)
