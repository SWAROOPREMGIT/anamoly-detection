"""
Consecutive-confidence alert decision engine and multi-channel alert manager.

Channels:
    A. Email via SMTP (environment-configured, never hardcoded)
    B. SMS via HTTP Gateway API (environment-configured, never hardcoded)
    C. Audible alarm (Windows winsound / terminal bell fallback, non-blocking)

Cooldown behavior:
    Once an alert triggers, repeated positive predictions during `cooldown_seconds`
    (default 60s) do NOT dispatch repeated emails/SMS/sound or record duplicate clips.
    After cooldown expires, a new or ongoing incident must accumulate
    `consecutive_clips_required` consecutive positive clips again to trigger a new alert.
"""

from __future__ import annotations

import base64
import json
import logging
import smtplib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from realtime.config import RealtimeConfig
from realtime.event_logger import EventLogEntry, EventLogger
from realtime.event_recorder import EventRecorder

logger = logging.getLogger(__name__)


@dataclass
class AlertDecision:
    """Decision state returned on every evaluated clip."""

    is_positive: bool
    consecutive_count: int
    required_consecutive: int
    should_trigger: bool
    in_cooldown: bool
    cooldown_remaining_seconds: float
    status_label: str  # IDLE | VERIFYING | ALERT_GENERATED | COOLDOWN


@dataclass
class AlertOutcome:
    """Full record returned when an alert is confirmed and dispatched."""

    timestamp: str
    event_type: str
    confidence: float
    camera_id: str
    model_name: str
    clip_path: str
    email_status: str
    sms_status: str
    sound_played: bool
    alert_status: str


class AlertManager:
    """
    Coordinates consecutive-confidence confirmation, cooldown suppression, event clip
    recording, CSV logging, and multi-channel dispatch (Email, SMS, Sound).
    """

    def __init__(
        self,
        config: RealtimeConfig,
        recorder: Optional[EventRecorder] = None,
        event_logger: Optional[EventLogger] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.recorder = recorder or EventRecorder(
            events_dir=config.events_dir, fps=config.clip_fps
        )
        self.event_logger = event_logger or EventLogger(csv_path=config.event_log_csv)
        self._clock = clock
        self._lock = threading.Lock()

        self._consecutive_counts: Dict[str, int] = {}
        self._last_alert_times: Dict[str, float] = {}
        self._alarm_lock = threading.Lock()

    @property
    def consecutive_count(self) -> int:
        """Backward-compatible consecutive positive count for the configured camera_id."""
        return self._consecutive_counts.get(self.config.camera_id, 0)

    @consecutive_count.setter
    def consecutive_count(self, value: int) -> None:
        self._consecutive_counts[self.config.camera_id] = value

    def remaining_cooldown(self, camera_id: Optional[str] = None) -> float:
        """Return remaining cooldown seconds for `camera_id` (0.0 if ready to alert)."""
        cam = camera_id or self.config.camera_id
        with self._lock:
            last = self._last_alert_times.get(cam)
            if last is None:
                return 0.0
            elapsed = self._clock() - last
            return max(0.0, self.config.alert_cooldown_seconds - elapsed)

    def evaluate_confidence(
        self, fight_confidence: float, camera_id: Optional[str] = None
    ) -> AlertDecision:
        """
        Apply consecutive-clip threshold and cooldown rules per `camera_id`.

        - Positive (`fight_confidence >= threshold`): increments consecutive counter.
        - Negative (`fight_confidence < threshold`): resets consecutive counter to 0.
        - Confirmation (`consecutive_count >= consecutive_clips_required`):
          triggers alert if outside cooldown, then resets counter so post-cooldown
          incidents also require N consecutive positive clips.
        """
        cam = camera_id or self.config.camera_id
        with self._lock:
            now = self._clock()
            last_alert = self._last_alert_times.get(cam)
            cooldown_rem = (
                max(0.0, self.config.alert_cooldown_seconds - (now - last_alert))
                if last_alert is not None
                else 0.0
            )
            in_cooldown = cooldown_rem > 0.0
            is_positive = fight_confidence >= self.config.confidence_threshold

            if not is_positive:
                self._consecutive_counts[cam] = 0
                return AlertDecision(
                    is_positive=False,
                    consecutive_count=0,
                    required_consecutive=self.config.consecutive_clips_required,
                    should_trigger=False,
                    in_cooldown=in_cooldown,
                    cooldown_remaining_seconds=cooldown_rem,
                    status_label="COOLDOWN" if in_cooldown else "IDLE",
                )

            if in_cooldown:
                # Suppress re-triggering during cooldown and require a fresh N-clip streak once cooldown ends
                self._consecutive_counts[cam] = 0
                return AlertDecision(
                    is_positive=True,
                    consecutive_count=0,
                    required_consecutive=self.config.consecutive_clips_required,
                    should_trigger=False,
                    in_cooldown=True,
                    cooldown_remaining_seconds=cooldown_rem,
                    status_label="COOLDOWN",
                )

            new_count = self._consecutive_counts.get(cam, 0) + 1
            self._consecutive_counts[cam] = new_count
            if new_count >= self.config.consecutive_clips_required:
                self._last_alert_times[cam] = now
                self._consecutive_counts[cam] = 0
                return AlertDecision(
                    is_positive=True,
                    consecutive_count=new_count,
                    required_consecutive=self.config.consecutive_clips_required,
                    should_trigger=True,
                    in_cooldown=False,
                    cooldown_remaining_seconds=0.0,
                    status_label="ALERT_GENERATED",
                )

            return AlertDecision(
                is_positive=True,
                consecutive_count=new_count,
                required_consecutive=self.config.consecutive_clips_required,
                should_trigger=False,
                in_cooldown=False,
                cooldown_remaining_seconds=0.0,
                status_label="VERIFYING",
            )

    def process_prediction(
        self,
        fight_confidence: float,
        event_type: str,
        model_name: str,
        frames_bgr: Optional[Sequence[np.ndarray]] = None,
        is_dummy_model: bool = False,
        camera_id: Optional[str] = None,
    ) -> Tuple[AlertDecision, Optional[AlertOutcome]]:
        """Evaluate prediction and, if confirmed, record clip, log CSV, and dispatch alerts."""
        cam = camera_id or self.config.camera_id
        decision = self.evaluate_confidence(fight_confidence, camera_id=cam)
        if not decision.should_trigger:
            return decision, None

        outcome = self.dispatch_confirmed_alert(
            event_type=event_type,
            fight_confidence=fight_confidence,
            model_name=model_name,
            frames_bgr=frames_bgr,
            is_dummy_model=is_dummy_model,
            camera_id=cam,
        )
        return decision, outcome

    def dispatch_confirmed_alert(
        self,
        event_type: str,
        fight_confidence: float,
        model_name: str,
        frames_bgr: Optional[Sequence[np.ndarray]] = None,
        is_dummy_model: bool = False,
        camera_id: Optional[str] = None,
    ) -> AlertOutcome:
        """Persist event clip & CSV log, then notify configured channels."""
        cam = camera_id or self.config.camera_id
        now_utc = datetime.now(timezone.utc)
        timestamp_iso = now_utc.isoformat()

        saved_path: Optional[Path] = None
        if frames_bgr:
            saved_path = self.recorder.save_clip(frames_bgr, timestamp=now_utc)
        clip_path_str = str(saved_path) if saved_path else ""

        subject = f"[AnomalyGuard] {event_type} Confirmed ({fight_confidence:.1%}) - {cam}"
        body = (
            f"Event Type: {event_type}\n"
            f"Timestamp (UTC): {timestamp_iso}\n"
            f"Fight Confidence: {fight_confidence:.2%}\n"
            f"Camera / Source ID: {cam} ({self.config.resolve_source()})\n"
            f"Model: {model_name}\n"
            f"Event Clip Location: {clip_path_str or 'N/A'}\n"
        )

        # Safety guard: during dummy testing, do not send real external emails/SMS
        # unless explicitly enabled via config.
        allow_external = (not is_dummy_model) or (
            self.config.email_enabled or self.config.sms_enabled
        )

        if self.config.async_alert_dispatch:
            email_status = (
                "queued"
                if (allow_external and self.config.email_enabled and self._smtp_ready())
                else self._email_skip_reason()
            )
            sms_status = (
                "queued"
                if (allow_external and self.config.sms_enabled and self._sms_ready())
                else self._sms_skip_reason()
            )
            sound_played = self.config.sound_enabled
            threading.Thread(
                target=self._dispatch_channels,
                args=(subject, body, allow_external),
                daemon=True,
            ).start()
        else:
            email_status = (
                self.send_email_alert(subject, body)
                if (allow_external and self.config.email_enabled)
                else self._email_skip_reason()
            )
            sms_status = (
                self.send_sms_alert(body)
                if (allow_external and self.config.sms_enabled)
                else self._sms_skip_reason()
            )
            sound_played = self.play_audible_alarm() if self.config.sound_enabled else False

        alert_status = f"email={email_status};sms={sms_status};sound={sound_played}"
        self.event_logger.log(
            EventLogEntry(
                timestamp=timestamp_iso,
                event_type=event_type,
                confidence=fight_confidence,
                camera_id=cam,
                model_name=model_name,
                clip_path=clip_path_str,
                alert_status=alert_status,
            )
        )

        logger.warning(
            "ALERT GENERATED: type=%s conf=%.2f cam=%s model=%s clip=%s (%s)",
            event_type,
            fight_confidence,
            cam,
            model_name,
            clip_path_str or "none",
            alert_status,
        )

        return AlertOutcome(
            timestamp=timestamp_iso,
            event_type=event_type,
            confidence=round(float(fight_confidence), 4),
            camera_id=cam,
            model_name=model_name,
            clip_path=clip_path_str,
            email_status=email_status,
            sms_status=sms_status,
            sound_played=sound_played,
            alert_status=alert_status,
        )

    def _dispatch_channels(self, subject: str, body: str, allow_external: bool) -> None:
        if allow_external and self.config.email_enabled:
            self.send_email_alert(subject, body)
        if allow_external and self.config.sms_enabled:
            self.send_sms_alert(body)
        if self.config.sound_enabled:
            self.play_audible_alarm()

    def _smtp_ready(self) -> bool:
        return bool(self.config.smtp_host and self.config.alert_email_to)

    def _sms_ready(self) -> bool:
        return bool(self.config.sms_gateway_url and self.config.sms_to)

    def _email_skip_reason(self) -> str:
        if not self.config.email_enabled:
            return "disabled"
        return "missing_credentials"

    def _sms_skip_reason(self) -> str:
        if not self.config.sms_enabled:
            return "disabled"
        return "missing_credentials"

    def send_email_alert(self, subject: str, body: str) -> str:
        """Send email via SMTP using env-configured credentials."""
        if not self._smtp_ready():
            logger.info("SMTP credentials unavailable; logging email alert locally.")
            return "missing_credentials"

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = (
            self.config.alert_email_from
            or self.config.smtp_user
            or "alerts@anomalyguard.local"
        )
        msg["To"] = self.config.alert_email_to
        msg.set_content(body)

        try:
            with smtplib.SMTP(self.config.smtp_host, self.config.smtp_port, timeout=10) as smtp:
                if self.config.smtp_use_tls:
                    smtp.starttls()
                if self.config.smtp_user and self.config.smtp_password:
                    smtp.login(self.config.smtp_user, self.config.smtp_password)
                smtp.send_message(msg)
            logger.info("SMTP email alert sent to %s", self.config.alert_email_to)
            return "sent"
        except Exception as exc:
            logger.error("SMTP email alert failed: %s", exc)
            return f"error:{exc}"

    def send_sms_alert(self, message: str) -> str:
        """Send SMS via configurable HTTP/REST gateway API."""
        if not self._sms_ready():
            logger.info("SMS credentials unavailable; logging SMS alert locally.")
            return "missing_credentials"

        url = self.config.sms_gateway_url
        headers = {}
        if "api.twilio.com" in url:
            payload = urllib.parse.urlencode(
                {
                    "To": self.config.sms_to,
                    "From": self.config.sms_from,
                    "Body": message[:160],
                }
            ).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            if self.config.sms_api_key and self.config.sms_auth_token:
                creds = f"{self.config.sms_api_key}:{self.config.sms_auth_token}"
                b64 = base64.b64encode(creds.encode("utf-8")).decode("ascii")
                headers["Authorization"] = f"Basic {b64}"
        else:
            payload = json.dumps(
                {
                    "to": self.config.sms_to,
                    "from": self.config.sms_from,
                    "message": message[:320],
                }
            ).encode("utf-8")
            headers["Content-Type"] = "application/json"
            if self.config.sms_api_key:
                headers["Authorization"] = f"Bearer {self.config.sms_api_key}"

        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                code = getattr(resp, "status", 200)
                if 200 <= code < 300:
                    logger.info("SMS alert sent to %s", self.config.sms_to)
                    return "sent"
                return f"http_{code}"
        except (urllib.error.URLError, Exception) as exc:
            logger.error("SMS gateway request failed: %s", exc)
            return f"error:{exc}"

    def play_audible_alarm(self) -> bool:
        """Play audible alarm for `alarm_duration_seconds`, handling missing audio gracefully."""
        if not self.config.sound_enabled:
            return False

        with self._alarm_lock:
            duration_ms = max(150, int(self.config.alarm_duration_seconds * 1000))
            try:
                import winsound

                pulse_ms = min(250, duration_ms)
                pulses = max(1, duration_ms // pulse_ms)
                for idx in range(min(pulses, 6)):
                    freq = 1200 if idx % 2 == 0 else 1550
                    winsound.Beep(freq, pulse_ms)
                return True
            except Exception:
                try:
                    print("\a", end="", flush=True)
                    return True
                except Exception:
                    logger.warning("Audible alarm hardware unavailable.")
                    return False
