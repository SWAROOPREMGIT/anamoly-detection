"""SMS delivery through Twilio or MSG91 (configured by environment)."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

import requests

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from .notification_config import DeliveryResult, write_outbox
else:
    from config import Config
    from services.notification_config import DeliveryResult, write_outbox

logger = logging.getLogger(__name__)

_E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def is_valid_number(number: Optional[str]) -> bool:
    return bool(number and _E164.match(number.strip()))


def _twilio(to: str, message: str) -> DeliveryResult:
    if not (Config.SMS_ACCOUNT_SID and Config.SMS_AUTH_TOKEN and Config.SMS_FROM_NUMBER):
        return DeliveryResult("sms", "not_configured", "Twilio credentials are incomplete.", recipient=to)
    response = requests.post(
        f"https://api.twilio.com/2010-04-01/Accounts/{Config.SMS_ACCOUNT_SID}/Messages.json",
        data={"To": to, "From": Config.SMS_FROM_NUMBER, "Body": message},
        auth=(Config.SMS_ACCOUNT_SID, Config.SMS_AUTH_TOKEN),
        timeout=15,
    )
    response.raise_for_status()
    payload: Dict[str, Any] = response.json()
    return DeliveryResult("sms", "sent", "SMS accepted by Twilio.",
                          provider_message_id=payload.get("sid"), recipient=to)


def _msg91(to: str, message: str) -> DeliveryResult:
    if not (Config.SMS_API_KEY and Config.SMS_SENDER_ID):
        return DeliveryResult("sms", "not_configured", "MSG91 credentials are incomplete.", recipient=to)
    response = requests.post(
        "https://control.msg91.com/api/v5/sms",
        json={
            "sender": Config.SMS_SENDER_ID,
            "route": "4",
            "country": "91",
            "mobiles": to.lstrip("+"),
            "message": message,
        },
        headers={"authkey": Config.SMS_API_KEY, "Content-Type": "application/json"},
        timeout=15,
    )
    response.raise_for_status()
    payload: Dict[str, Any] = response.json()
    return DeliveryResult("sms", "sent", "SMS accepted by MSG91.",
                          provider_message_id=str(payload.get("message") or payload.get("request_id") or ""),
                          recipient=to)


def send_sms(to: Optional[str], message: str, event_id: Optional[str] = None) -> DeliveryResult:
    """Send one SMS. Returns failed for invalid numbers and provider errors."""
    if not is_valid_number(to):
        return DeliveryResult("sms", "failed", "Recipient must be an E.164 number, e.g. +919876543210.",
                              recipient=to)
    assert to is not None
    to = to.strip()

    if Config.NOTIFICATION_TEST_MODE:
        write_outbox("sms", to, f"event {event_id or '-'}", message)
        return DeliveryResult("sms", "mocked", "SMS mocked (test mode).", recipient=to)

    provider = Config.SMS_PROVIDER
    try:
        if provider == "twilio":
            return _twilio(to, message)
        if provider == "msg91":
            return _msg91(to, message)
        write_outbox("sms", to, f"event {event_id or '-'}", message)
        return DeliveryResult("sms", "not_configured",
                              "No SMS provider configured (set SMS_PROVIDER).", recipient=to)
    except Exception as exc:
        logger.error("SMS delivery failed: %s", exc)
        return DeliveryResult("sms", "failed", str(exc), recipient=to)
