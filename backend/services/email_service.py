"""Email delivery for verification and emergency notifications.

Supports the Brevo Transactional Email API and SMTP. Credentials come only
from backend environment variables.
"""

from __future__ import annotations

import logging
import re
import smtplib
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Optional

import requests

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from .notification_config import DeliveryResult, write_outbox
else:
    from config import Config
    from services.notification_config import DeliveryResult, write_outbox

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
BREVO_ENDPOINT = "https://api.brevo.com/v3/smtp/email"


def valid_email(value: Optional[str]) -> bool:
    return bool(value and len(value) <= 254 and _EMAIL_RE.match(value))


def sender_address() -> str:
    if Config.EMAIL_PROVIDER == "brevo":
        return Config.BREVO_SENDER_EMAIL
    return Config.EMAIL_FROM_ADDRESS or Config.ALERT_EMAIL_FROM


def is_configured() -> bool:
    if Config.EMAIL_PROVIDER == "brevo":
        return bool(Config.BREVO_API_KEY and valid_email(Config.BREVO_SENDER_EMAIL))
    return bool(Config.SMTP_HOST and sender_address())


def _send_brevo(to: str, subject: str, html: str, text: str) -> DeliveryResult:
    if not Config.BREVO_API_KEY:
        write_outbox("email", to, subject, text)
        return DeliveryResult("email", "not_configured",
                              "BREVO_API_KEY is not configured.", recipient=to)
    if not valid_email(Config.BREVO_SENDER_EMAIL):
        return DeliveryResult("email", "failed",
                              "BREVO_SENDER_EMAIL is missing or invalid (use a verified sender).",
                              recipient=to)
    try:
        response = requests.post(
            BREVO_ENDPOINT,
            json={
                "sender": {"name": Config.BREVO_SENDER_NAME or "VeoNex",
                           "email": Config.BREVO_SENDER_EMAIL},
                "to": [{"email": to}],
                "subject": subject,
                "htmlContent": html,
                "textContent": text,
            },
            headers={
                "api-key": Config.BREVO_API_KEY,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=15,
        )
    except requests.Timeout:
        return DeliveryResult("email", "failed", "Brevo request timed out.", recipient=to)
    except requests.RequestException as exc:
        return DeliveryResult("email", "failed", f"Brevo network error: {exc}", recipient=to)

    if response.status_code in (401, 403):
        return DeliveryResult("email", "failed", "Brevo rejected the API key.", recipient=to)
    if response.status_code >= 400:
        detail = ""
        try:
            detail = str((response.json() or {}).get("message") or "")
        except Exception:
            detail = ""
        return DeliveryResult("email", "failed",
                              f"Brevo API error {response.status_code}" + (f": {detail}" if detail else ""),
                              recipient=to)

    try:
        payload = response.json() or {}
    except Exception:
        payload = {}
    message_id = payload.get("messageId")
    logger.info("Brevo accepted an email for %s", to)
    return DeliveryResult("email", "sent", "Brevo accepted the email.",
                          provider_message_id=message_id, recipient=to)


def _send_smtp(to: str, subject: str, html: str, text: str) -> DeliveryResult:
    if not Config.SMTP_HOST or not sender_address():
        write_outbox("email", to, subject, text)
        return DeliveryResult("email", "not_configured",
                              "SMTP host or sender address is not configured.", recipient=to)

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender_address()
    message["To"] = to
    message_id = make_msgid(domain="vionex.local")
    message["Message-ID"] = message_id
    message.set_content(text)
    message.add_alternative(html, subtype="html")

    try:
        factory = smtplib.SMTP_SSL if Config.SMTP_PORT == 465 else smtplib.SMTP
        with factory(Config.SMTP_HOST, Config.SMTP_PORT, timeout=15) as server:
            if Config.SMTP_USE_TLS and Config.SMTP_PORT != 465:
                server.starttls()
            if Config.SMTP_USERNAME and Config.SMTP_PASSWORD:
                server.login(Config.SMTP_USERNAME, Config.SMTP_PASSWORD)
            server.send_message(message)
    except Exception as exc:
        logger.error("SMTP delivery failed: %s", exc)
        return DeliveryResult("email", "failed", str(exc), recipient=to)

    logger.info("SMTP accepted an email for %s", to)
    return DeliveryResult("email", "sent", "Email accepted by SMTP server.",
                          provider_message_id=message_id, recipient=to)


def send_email(to: Optional[str], subject: str, html: str, text: str) -> DeliveryResult:
    """Send one HTML email with a plain-text fallback. Never raises."""
    if not valid_email(to):
        return DeliveryResult("email", "failed", "Recipient email address is invalid.", recipient=to)
    assert to is not None

    if Config.NOTIFICATION_TEST_MODE:
        write_outbox("email", to, subject, text)
        return DeliveryResult("email", "mocked", "Email mocked (test mode).", recipient=to)

    if Config.EMAIL_PROVIDER == "brevo":
        return _send_brevo(to, subject, html, text)
    if Config.EMAIL_PROVIDER == "smtp":
        return _send_smtp(to, subject, html, text)

    write_outbox("email", to, subject, text)
    return DeliveryResult("email", "not_configured",
                          f"Unsupported EMAIL_PROVIDER '{Config.EMAIL_PROVIDER}'.", recipient=to)
