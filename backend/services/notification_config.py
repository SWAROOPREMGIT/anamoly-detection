"""Shared configuration helpers and delivery result types for notifications."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

_OUTBOX_LOCK = threading.Lock()


@dataclass(frozen=True)
class DeliveryResult:
    """Outcome of one provider call. Never claims delivery unless the provider did."""

    channel: str
    status: str  # sent | mocked | not_configured | failed
    detail: str = ""
    provider_message_id: Optional[str] = None
    recipient: Optional[str] = None


def outbox_path() -> str:
    return os.path.join(Config.RESULTS_FOLDER, "notification_outbox.log")


def write_outbox(channel: str, recipient: str, subject: str, body: str) -> None:
    """Persist a not-delivered message locally so developers can inspect it.

    Used only when a provider is not configured or the app runs in test mode;
    it never substitutes for real delivery.
    """
    os.makedirs(Config.RESULTS_FOLDER, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat()
    entry = f"--- {stamp} | {channel} | {recipient} | {subject}\n{body}\n\n"
    with _OUTBOX_LOCK:
        with open(outbox_path(), "a", encoding="utf-8") as handle:
            handle.write(entry)


def mask_email(value: Optional[str]) -> Optional[str]:
    if not value or "@" not in value:
        return value
    local, domain = value.split("@", 1)
    return f"{local[:1]}***@{domain}"


def mask_phone(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) <= 4:
        return "***" + digits
    return "+" + digits[:2] + "*" * max(0, len(digits) - 6) + digits[-4:]


def mask_recipient(channel: str, value: Optional[str]) -> Optional[str]:
    return mask_email(value) if channel == "email" else mask_phone(value)
