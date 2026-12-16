"""
Multi-channel alert notification service (Email, SMS, and Audible Alarm).

Each channel is configured via environment variables, supports test/mock mode,
and executes in isolation so a failure in one channel never blocks other
channels or event persistence.
"""

from __future__ import annotations

import logging
import math
import platform
import smtplib
import threading
from email.message import EmailMessage
from typing import Any, Callable, Dict, List, Optional

import requests

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

logger = logging.getLogger(__name__)


def _parse_recipients(value: str) -> List[str]:
    return [addr.strip() for addr in (value or "").split(",") if addr.strip()]


class EmailNotifier:
    """SMTP email notification channel configured via environment variables."""

    def __init__(
        self,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
        smtp_username: Optional[str] = None,
        smtp_password: Optional[str] = None,
        use_tls: Optional[bool] = None,
        sender: Optional[str] = None,
        recipients: Optional[str] = None,
        test_mode: Optional[bool] = None,
        smtp_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.smtp_host = smtp_host if smtp_host is not None else Config.SMTP_HOST
        self.smtp_port = int(smtp_port if smtp_port is not None else Config.SMTP_PORT)
        self.smtp_username = smtp_username if smtp_username is not None else Config.SMTP_USERNAME
        self.smtp_password = smtp_password if smtp_password is not None else Config.SMTP_PASSWORD
        self.use_tls = Config.SMTP_USE_TLS if use_tls is None else bool(use_tls)
        self.sender = sender if sender is not None else Config.ALERT_EMAIL_FROM
        self.recipients = _parse_recipients(
            recipients if recipients is not None else Config.ALERT_EMAIL_TO
        )
        self.test_mode = Config.NOTIFICATION_TEST_MODE if test_mode is None else bool(test_mode)
        self._smtp_factory = smtp_factory
        self.sent_messages: List[Dict[str, Any]] = []

    def is_configured(self) -> bool:
        return bool(self.smtp_host and self.sender and self.recipients)

    def send(self, event: Dict[str, Any]) -> Dict[str, Any]:
        if not self.is_configured():
            logger.info("Email notification skipped: SMTP settings not configured.")
            return {"status": "not_configured", "detail": "SMTP host, sender, or recipient missing."}

        subject = (
            f"[Anomaly Alert] {event.get('anomaly_type', 'Anomaly')} "
            f"on camera {event.get('camera_id', 'unknown')} "
            f"({float(event.get('confidence', 0.0)):.1%})"
        )
        body = (
            f"Event ID: {event.get('event_id') or event.get('id')}\n"
            f"Timestamp: {event.get('timestamp')}\n"
            f"Camera: {event.get('camera_id')}\n"
            f"Anomaly Type: {event.get('anomaly_type')}\n"
            f"Confidence: {float(event.get('confidence', 0.0)):.2%}\n"
            f"Threshold: {float(event.get('threshold', 0.0)):.2%}\n"
            f"Consecutive Clips: {event.get('consecutive_clips')}\n"
            f"Clip Path: {event.get('clip_path') or 'pending'}\n"
        )

        if self.test_mode:
            record = {"to": self.recipients, "subject": subject, "body": body}
            self.sent_messages.append(record)
            logger.info("Email notification mocked (test mode) for %s", self.recipients)
            return {"status": "mocked", "detail": f"Mocked email to {', '.join(self.recipients)}"}

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.sender
        msg["To"] = ", ".join(self.recipients)
        msg.set_content(body)

        factory = self._smtp_factory or (
            smtplib.SMTP_SSL if self.smtp_port == 465 else smtplib.SMTP
        )
        with factory(self.smtp_host, self.smtp_port, timeout=10) as server:
            if self.use_tls and self.smtp_port != 465:
                server.starttls()
            if self.smtp_username and self.smtp_password:
                server.login(self.smtp_username, self.smtp_password)
            server.send_message(msg)

        logger.info("Email alert sent to %s", self.recipients)
        return {"status": "sent", "detail": f"Sent to {', '.join(self.recipients)}"}


class SMSNotifier:
    """Configurable HTTP SMS gateway notification channel."""

    def __init__(
        self,
        gateway_url: Optional[str] = None,
        api_key: Optional[str] = None,
        from_number: Optional[str] = None,
        to_number: Optional[str] = None,
        test_mode: Optional[bool] = None,
        http_post: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.gateway_url = gateway_url if gateway_url is not None else Config.SMS_GATEWAY_URL
        self.api_key = api_key if api_key is not None else Config.SMS_API_KEY
        self.from_number = from_number if from_number is not None else Config.SMS_FROM_NUMBER
        self.to_number = to_number if to_number is not None else Config.SMS_TO_NUMBER
        self.test_mode = Config.NOTIFICATION_TEST_MODE if test_mode is None else bool(test_mode)
        self._http_post = http_post
        self.sent_messages: List[Dict[str, Any]] = []

    def is_configured(self) -> bool:
        return bool(self.gateway_url and self.api_key and self.to_number)

    def send(self, event: Dict[str, Any]) -> Dict[str, Any]:
        if not self.is_configured():
            logger.info("SMS notification skipped: SMS gateway credentials not configured.")
            return {"status": "not_configured", "detail": "SMS gateway URL, API key, or recipient missing."}

        message = (
            f"ALERT [{event.get('camera_id', 'cam')}]: {event.get('anomaly_type', 'Anomaly')} "
            f"confirmed ({float(event.get('confidence', 0.0)):.1%}) at {event.get('timestamp', '')}"
        )
        payload = {
            "to": self.to_number,
            "from": self.from_number,
            "message": message,
            "event_id": event.get("event_id") or event.get("id"),
        }

        if self.test_mode:
            self.sent_messages.append(payload)
            logger.info("SMS notification mocked (test mode) for %s", self.to_number)
            return {"status": "mocked", "detail": f"Mocked SMS to {self.to_number}"}

        post_fn = self._http_post or requests.post
        response = post_fn(
            self.gateway_url,
            json=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            timeout=10,
        )
        response.raise_for_status()
        logger.info("SMS alert sent to %s", self.to_number)
        return {"status": "sent", "detail": f"Sent to {self.to_number}"}


class AudibleAlarmNotifier:
    """
    Local audible alarm channel with safe stop/reset and non-blocking playback.

    Prevents overlapping alarm playback when already active and handles
    unsupported/headless audio environments gracefully.
    """

    def __init__(
        self,
        enabled: Optional[bool] = None,
        frequency_hz: Optional[int] = None,
        duration_seconds: Optional[float] = None,
        test_mode: Optional[bool] = None,
        sound_backend: Optional[Callable[[int, float, threading.Event], None]] = None,
        async_playback: bool = True,
        continuous: bool = False,
    ) -> None:
        self.enabled = Config.ALARM_ENABLED if enabled is None else bool(enabled)
        self.frequency_hz = int(
            frequency_hz if frequency_hz is not None else Config.ALARM_FREQUENCY_HZ
        )
        self.duration_seconds = float(
            duration_seconds if duration_seconds is not None else Config.ALARM_DURATION_SECONDS
        )
        self.test_mode = Config.NOTIFICATION_TEST_MODE if test_mode is None else bool(test_mode)
        self._sound_backend = sound_backend
        self.async_playback = async_playback
        # When true, the beep repeats until stop()/reset() is called.
        self.continuous = bool(continuous)

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._playing = False
        self._thread: Optional[threading.Thread] = None
        self.trigger_count = 0

    @property
    def is_playing(self) -> bool:
        with self._lock:
            return self._playing

    def stop(self) -> None:
        """Stop an active alarm playback safely."""
        self._stop_event.set()
        thread: Optional[threading.Thread] = None
        with self._lock:
            self._playing = False
            thread = self._thread
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=1.0)
        with self._lock:
            self._thread = None

    def reset(self) -> None:
        """Stop any active alarm and clear playback state so future alerts can ring."""
        self.stop()
        self._stop_event.clear()

    def _default_sound_backend(self, freq_hz: int, duration_sec: float, stop_event: threading.Event) -> None:
        if stop_event.is_set():
            return
        if platform.system().lower() == "windows":
            try:
                import winsound
                winsound.Beep(max(37, min(32767, int(freq_hz))), max(50, int(duration_sec * 1000)))
                return
            except Exception as exc:
                logger.debug("winsound unavailable/failed: %s", exc)

        # Cross-platform fallback via sounddevice if audio output device exists
        try:
            import numpy as np
            import sounddevice as sd

            sample_rate = 22050
            t = np.linspace(0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
            tone = (0.3 * np.sin(2 * math.pi * freq_hz * t)).astype(np.float32)
            sd.play(tone, sample_rate)
            stop_event.wait(duration_sec)
            sd.stop()
            return
        except Exception as exc:
            raise RuntimeError(f"No supported audio output device available: {exc}") from exc

    def _run_backend(self) -> None:
        """Play the tone once, or repeat short beeps while continuous."""
        backend = self._sound_backend or self._default_sound_backend
        while not self._stop_event.is_set():
            duration = min(self.duration_seconds, 0.35) if self.continuous else self.duration_seconds
            backend(self.frequency_hz, duration, self._stop_event)
            if not self.continuous or self._stop_event.wait(0.2):
                break

    def _play_worker(self) -> None:
        try:
            self._run_backend()
        except Exception as exc:
            logger.warning("Audible alarm playback unsupported/failed: %s", exc)
        finally:
            with self._lock:
                self._playing = False

    def trigger(self, event: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.enabled:
            return {"status": "disabled", "detail": "Audible alarm is disabled by configuration."}

        with self._lock:
            if self._playing:
                return {"status": "already_active", "detail": "Alarm is already active."}
            self._stop_event.clear()
            self.trigger_count += 1

            if self.test_mode:
                return {"status": "mocked", "detail": "Audible alarm mocked (test mode)."}

            if not self.async_playback:
                self._playing = True
            else:
                self._playing = True
                self._thread = threading.Thread(
                    target=self._play_worker,
                    name="AudibleAlarmThread",
                    daemon=True,
                )
                self._thread.start()
                return {"status": "triggered", "detail": "Audible alarm started."}

        # Synchronous execution path (for deterministic tests with mocked backend)
        try:
            self._run_backend()
            return {"status": "triggered", "detail": "Audible alarm played."}
        except Exception as exc:
            logger.warning("Audible alarm unavailable: %s", exc)
            return {"status": "unavailable", "detail": str(exc)}
        finally:
            with self._lock:
                self._playing = False


class NotificationService:
    """
    Coordinates Email, SMS, and Audible Alarm channels independently.
    """

    def __init__(
        self,
        email_notifier: Optional[EmailNotifier] = None,
        sms_notifier: Optional[SMSNotifier] = None,
        alarm_notifier: Optional[AudibleAlarmNotifier] = None,
    ) -> None:
        self.email = email_notifier or EmailNotifier()
        self.sms = sms_notifier or SMSNotifier()
        self.alarm = alarm_notifier or AudibleAlarmNotifier()

    def notify(self, event: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Dispatch notifications across all channels without cross-channel failure propagation."""
        results: Dict[str, Dict[str, Any]] = {}

        for name, fn in (
            ("email", lambda: self.email.send(event)),
            ("sms", lambda: self.sms.send(event)),
            ("alarm", lambda: self.alarm.trigger(event)),
        ):
            try:
                results[name] = fn()
            except Exception as exc:
                logger.error("Notification channel '%s' failed: %s", name, exc, exc_info=True)
                results[name] = {"status": "failed", "detail": str(exc)}

        return results

    def stop_alarm(self) -> None:
        """Stop/reset the audible alarm safely."""
        self.alarm.reset()
