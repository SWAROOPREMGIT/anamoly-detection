"""
Queued multi-channel emergency notifications for confirmed alerts.

The live detection pipeline only enqueues work here, so provider latency can
never block inference. A background worker performs delivery with retries and
persists every outcome in the account database.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from . import account_service, email_service, sms_service, whatsapp_service
    from .notification_config import DeliveryResult
    from .notification_templates import build_email, build_sms, build_whatsapp
else:
    from config import Config
    from services import account_service, email_service, sms_service, whatsapp_service
    from services.notification_config import DeliveryResult
    from services.notification_templates import build_email, build_sms, build_whatsapp

logger = logging.getLogger(__name__)

CHANNELS = ("sms", "whatsapp", "email")

_QUEUE: "queue.Queue[int]" = queue.Queue()
_WORKER_LOCK = threading.Lock()
_WORKER: Optional[threading.Thread] = None
_STOP = threading.Event()

_RATE_LOCK = threading.Lock()
_TEST_LAST: Dict[int, float] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _channel_state(target: Dict[str, Any], channel: str) -> tuple:
    """(contact, verified, enabled) for one user and channel."""
    if channel == "email":
        return target["email"], bool(target["email_verified"]), bool(target["email_enabled"])
    if channel == "sms":
        return target["mobile_number"], bool(target["phone_verified"]), bool(target["sms_enabled"])
    return target["whatsapp_number"], bool(target["whatsapp_verified"]), bool(target["whatsapp_enabled"])


def create_event_deliveries(alert: Dict[str, Any]) -> List[int]:
    """Create at most one delivery per (event, user, channel); return new IDs."""
    camera_id = str(alert.get("camera_id") or alert.get("source") or "").strip()
    event_id = str(alert.get("id") or alert.get("event_id") or uuid.uuid4())
    event_type = str(alert.get("anomaly_type") or alert.get("type") or "Alert")
    confidence = alert.get("confidence")
    confidence = float(confidence) if confidence is not None else None

    created: List[int] = []
    for target in account_service.notification_targets(camera_id):
        for channel in CHANNELS:
            contact, verified, enabled = _channel_state(target, channel)
            if not (enabled and verified and contact):
                continue
            delivery_id = account_service.create_channel_delivery(
                event_id, int(target["user_id"]), channel, contact,
                event_type, camera_id, confidence,
            )
            if delivery_id is not None:
                created.append(delivery_id)
    return created


def enqueue_alert(alert: Dict[str, Any]) -> int:
    """Queue notifications for a confirmed alert. Never sends inline."""
    created = create_event_deliveries(alert)
    for delivery_id in created:
        _QUEUE.put(delivery_id)
    _ensure_worker()
    return len(created)


def _ensure_worker() -> None:
    if not Config.NOTIFICATION_WORKER_ENABLED:
        return
    global _WORKER
    with _WORKER_LOCK:
        if _WORKER is None or not _WORKER.is_alive():
            _STOP.clear()
            _WORKER = threading.Thread(
                target=_worker_loop, name="EmergencyNotificationWorker", daemon=True
            )
            _WORKER.start()


def _worker_loop() -> None:
    while not _STOP.is_set():
        try:
            delivery_id = _QUEUE.get(timeout=0.5)
        except queue.Empty:
            continue
        try:
            process_delivery(delivery_id)
        except Exception:
            logger.exception("Unhandled emergency notification error for delivery %s", delivery_id)
        finally:
            _QUEUE.task_done()


def _send(row: Dict[str, Any], camera_name: str) -> DeliveryResult:
    event = {
        "id": row["event_id"],
        "event_id": row["event_id"],
        "anomaly_type": row["event_type"],
        "camera_id": row["camera_id"],
        "confidence": row["confidence"],
        "timestamp": row["created_at"],
    }
    channel = row["channel"]
    if channel == "sms":
        return sms_service.send_sms(row["recipient"], build_sms(event, camera_name), event_id=row["event_id"])
    if channel == "whatsapp":
        return whatsapp_service.send_whatsapp(row["recipient"], build_whatsapp(event, camera_name))
    subject, html, text = build_email(event, camera_name, row["full_name"] or row["username"])
    return email_service.send_email(row["recipient"], subject, html, text)


def process_delivery(delivery_id: int) -> Optional[DeliveryResult]:
    """Attempt delivery with bounded retries and persist the outcome."""
    row = account_service.get_channel_delivery(delivery_id)
    if row is None:
        return None
    if row["status"] in ("sent", "mocked"):
        return DeliveryResult(row["channel"], row["status"], "Already delivered.")

    camera_name = account_service.camera_display_name(row["user_id"], row["camera_id"]) or row["camera_id"]
    attempts = int(row["attempts"] or 0)
    result: Optional[DeliveryResult] = None

    while attempts < Config.NOTIFICATION_MAX_ATTEMPTS:
        attempts += 1
        result = _send(row, camera_name)
        if result.status in ("sent", "mocked"):
            account_service.finish_channel_delivery(
                delivery_id, status=result.status, provider_message_id=result.provider_message_id,
                attempts=attempts, sent_at=_now(),
            )
            return result
        if result.status == "not_configured":
            account_service.finish_channel_delivery(
                delivery_id, status="not_configured", error=result.detail, attempts=attempts,
            )
            return result
        if attempts < Config.NOTIFICATION_MAX_ATTEMPTS:
            time.sleep(max(0.0, Config.NOTIFICATION_RETRY_DELAY_SECONDS) * attempts)

    account_service.finish_channel_delivery(
        delivery_id, status="failed",
        error=(result.detail if result else "Delivery failed."), attempts=attempts,
    )
    return result


def process_all_pending() -> int:
    """Drain the queue synchronously (tests and explicit admin runs)."""
    processed = 0
    while True:
        try:
            delivery_id = _QUEUE.get_nowait()
        except queue.Empty:
            break
        try:
            process_delivery(delivery_id)
            processed += 1
        finally:
            _QUEUE.task_done()
    return processed


def pending_count() -> int:
    return _QUEUE.qsize()


def send_test_notification(user_id: int, channel: str) -> Dict[str, Any]:
    """Send one explicit test message to a verified contact and record it."""
    if channel not in CHANNELS:
        raise ValueError("channel must be sms, whatsapp or email")
    profile = account_service.get_profile(user_id)
    if profile is None:
        raise ValueError("Account not found.")
    target = {
        "email": profile["contact"]["email"],
        "email_verified": profile["verification"]["email"],
        "email_enabled": True,
        "mobile_number": profile["contact"]["mobileNumber"],
        "phone_verified": profile["verification"]["phone"],
        "sms_enabled": True,
        "whatsapp_number": profile["contact"]["whatsappNumber"],
        "whatsapp_verified": profile["verification"]["whatsapp"],
        "whatsapp_enabled": True,
    }
    contact, verified, _ = _channel_state(target, channel)
    if not contact:
        raise ValueError(f"Add a {channel} contact first.")
    if not verified:
        raise ValueError(f"Verify the {channel} contact first.")

    with _RATE_LOCK:
        elapsed = time.monotonic() - _TEST_LAST.get(int(user_id), 0.0)
        if elapsed < Config.OTP_RESEND_SECONDS:
            raise ValueError("Please wait before sending another test notification.")
        _TEST_LAST[int(user_id)] = time.monotonic()

    event_id = f"test-{uuid.uuid4()}"
    delivery_id = account_service.create_channel_delivery(
        event_id, int(user_id), channel, contact, "Test Alert", "manual", None,
    )
    process_delivery(int(delivery_id))
    history = account_service.list_channel_history(user_id, limit=1, channel=channel)
    return {"delivery": history[0] if history else None}


def reset_rate_limits() -> None:
    """Testing helper: clear OTP and test-message throttles."""
    account_service.reset_otp_rate_limit()
    with _RATE_LOCK:
        _TEST_LAST.clear()


def reset_for_tests() -> None:
    """Testing helper: drain the queue and clear throttles."""
    while True:
        try:
            _QUEUE.get_nowait()
            _QUEUE.task_done()
        except queue.Empty:
            break
    reset_rate_limits()
