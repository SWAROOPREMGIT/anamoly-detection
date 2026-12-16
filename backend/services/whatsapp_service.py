"""WhatsApp Business Cloud API delivery."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

import requests

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from .notification_config import DeliveryResult, write_outbox
    from .sms_service import is_valid_number
else:
    from config import Config
    from services.notification_config import DeliveryResult, write_outbox
    from services.sms_service import is_valid_number

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(Config.WHATSAPP_ACCESS_TOKEN and Config.WHATSAPP_PHONE_NUMBER_ID)


def send_whatsapp(
    to: Optional[str],
    message: str,
    template_parameters: Optional[list] = None,
) -> DeliveryResult:
    """Send a WhatsApp message. Never raises."""
    if not is_valid_number(to):
        return DeliveryResult("whatsapp", "failed",
                              "Recipient must be an E.164 number, e.g. +919876543210.", recipient=to)
    assert to is not None
    to = to.strip()

    if Config.NOTIFICATION_TEST_MODE:
        write_outbox("whatsapp", to, "emergency alert", message)
        return DeliveryResult("whatsapp", "mocked", "WhatsApp message mocked (test mode).", recipient=to)

    if not is_configured():
        write_outbox("whatsapp", to, "emergency alert", message)
        return DeliveryResult("whatsapp", "not_configured",
                              "WhatsApp access token or phone number ID is not configured.", recipient=to)

    if Config.WHATSAPP_TEMPLATE_NAME:
        payload: Dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": to.lstrip("+"),
            "type": "template",
            "template": {
                "name": Config.WHATSAPP_TEMPLATE_NAME,
                "language": {"code": Config.WHATSAPP_TEMPLATE_LANG},
                "components": [{
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": str(value)} for value in (template_parameters or [])
                    ],
                }],
            },
        }
    else:
        payload = {
            "messaging_product": "whatsapp",
            "to": to.lstrip("+"),
            "type": "text",
            "text": {"preview_url": False, "body": message},
        }

    try:
        response = requests.post(
            f"https://graph.facebook.com/v20.0/{Config.WHATSAPP_PHONE_NUMBER_ID}/messages",
            json=payload,
            headers={
                "Authorization": f"Bearer {Config.WHATSAPP_ACCESS_TOKEN}",
                "Content-Type": "application/json",
            },
            timeout=15,
        )
        response.raise_for_status()
        body: Dict[str, Any] = response.json()
        message_id = (body.get("messages") or [{}])[0].get("id")
        return DeliveryResult("whatsapp", "sent", "WhatsApp message accepted by Meta.",
                              provider_message_id=message_id, recipient=to)
    except Exception as exc:
        logger.error("WhatsApp delivery failed: %s", exc)
        return DeliveryResult("whatsapp", "failed", str(exc), recipient=to)
