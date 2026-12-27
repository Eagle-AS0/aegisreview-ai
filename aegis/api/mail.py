"""Outbound e-mail (SMTP) — optional and honest.

When SMTP_HOST/SMTP_FROM are not configured every caller receives a clear
"not configured" answer instead of a fake success (see auth_email.py). This
module only knows how to deliver: plain text always, optional branded HTML
alternative when the caller provides one. No credentials or tokens are ever
logged here.
"""

from __future__ import annotations

from email.message import EmailMessage

import smtplib

from ..config import settings


def mail_configured() -> bool:
    return settings.smtp_configured


def send_mail(to: str, subject: str, body: str, html: str | None = None) -> None:
    """Send one message. Raises on failure — callers surface the error
    rather than claiming the mail was sent. ``html`` (optional) adds an
    HTML alternative part; clients without HTML support still see ``body``.
    """
    if not mail_configured():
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
            pass  # server already speaks TLS
        if settings.SMTP_USER:
            srv.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        srv.send_message(msg)
