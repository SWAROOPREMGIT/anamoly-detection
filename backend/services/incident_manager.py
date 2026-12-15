"""
Confidence validation and thread-safe alert cooldown management.

Implements:
    - Consecutive positive clip confirmation (default: >= 0.80 for 3 clips)
    - Counter reset on low confidence, non-anomalous class, or monitoring stop
    - Thread-safe per-incident (camera_id, anomaly_type) alert cooldown
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Sequence, Tuple


@dataclass(frozen=True)
class ValidationOutcome:
    """Result of evaluating one clip prediction against confirmation rules."""

    confirmed: bool
    status: str  # "normal" | "pending_confirmation" | "anomaly_confirmed"
    predicted_class: str
    confidence: float
    threshold: float
    consecutive_count: int
    required_clips: int


class ConfidenceValidator:
    """
    Validates consecutive anomalous predictions before confirming an incident.
    """

    def __init__(
        self,
        confidence_threshold: float = 0.80,
        consecutive_clips_required: int = 3,
        anomaly_classes: Optional[Sequence[str]] = None,
    ) -> None:
        if not 0.0 <= confidence_threshold <= 1.0:
            raise ValueError("confidence_threshold must be between 0.0 and 1.0")
        if consecutive_clips_required < 1:
            raise ValueError("consecutive_clips_required must be >= 1")

        self.confidence_threshold = float(confidence_threshold)
        self.consecutive_clips_required = int(consecutive_clips_required)
        self.anomaly_classes = set(anomaly_classes or ("Fight", "Fall", "Intrusion"))

        self._lock = threading.Lock()
        self._consecutive_count = 0
        self._current_anomaly_class: Optional[str] = None

    @property
    def consecutive_count(self) -> int:
        with self._lock:
            return self._consecutive_count

    @property
    def current_anomaly_class(self) -> Optional[str]:
        with self._lock:
            return self._current_anomaly_class

    def reset(self) -> None:
        """Reset consecutive counter (e.g., on negative prediction or stop)."""
        with self._lock:
            self._consecutive_count = 0
            self._current_anomaly_class = None

    def evaluate(self, predicted_class: str, confidence: float) -> ValidationOutcome:
        """Evaluate a single clip prediction and update consecutive state."""
        conf = float(confidence)
        with self._lock:
            is_anomaly = predicted_class in self.anomaly_classes
            if not is_anomaly or conf < self.confidence_threshold:
                self._consecutive_count = 0
                self._current_anomaly_class = None
                return ValidationOutcome(
                    confirmed=False,
                    status="normal",
                    predicted_class=predicted_class,
                    confidence=conf,
                    threshold=self.confidence_threshold,
                    consecutive_count=0,
                    required_clips=self.consecutive_clips_required,
                )

            if self._current_anomaly_class == predicted_class:
                self._consecutive_count += 1
            else:
                self._current_anomaly_class = predicted_class
                self._consecutive_count = 1

            confirmed = self._consecutive_count >= self.consecutive_clips_required
            status = "anomaly_confirmed" if confirmed else "pending_confirmation"
            return ValidationOutcome(
                confirmed=confirmed,
                status=status,
                predicted_class=predicted_class,
                confidence=conf,
                threshold=self.confidence_threshold,
                consecutive_count=self._consecutive_count,
                required_clips=self.consecutive_clips_required,
            )


class AlertCooldownManager:
    """
    Thread-safe cooldown tracker keyed by (camera_id, anomaly_type).

    Ensures duplicate incident alerts and notifications are suppressed during
    the configured cooldown window (default: 60 seconds).
    """

    def __init__(
        self,
        cooldown_seconds: float = 60.0,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        if cooldown_seconds < 0:
            raise ValueError("cooldown_seconds must be >= 0")
        self.cooldown_seconds = float(cooldown_seconds)
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._last_triggered: Dict[Tuple[str, str], float] = {}

    @staticmethod
    def _incident_key(camera_id: str, anomaly_type: str) -> Tuple[str, str]:
        return (str(camera_id or "default").strip(), str(anomaly_type).strip())

    def try_acquire(self, camera_id: str, anomaly_type: str) -> Tuple[bool, float]:
        """
        Atomically check whether an alert can fire for (camera_id, anomaly_type)
        and, if allowed, record the trigger timestamp immediately.

        Returns:
            (allowed, remaining_cooldown_seconds)
        """
        key = self._incident_key(camera_id, anomaly_type)
        now = self._clock()
        with self._lock:
            last = self._last_triggered.get(key)
            if last is not None and self.cooldown_seconds > 0:
                elapsed = now - last
                if elapsed < self.cooldown_seconds:
                    remaining = round(self.cooldown_seconds - elapsed, 3)
                    return False, remaining

            self._last_triggered[key] = now
            return True, 0.0

    def is_in_cooldown(self, camera_id: str, anomaly_type: str) -> Tuple[bool, float]:
        """Non-mutating check of remaining cooldown for an incident key."""
        key = self._incident_key(camera_id, anomaly_type)
        now = self._clock()
        with self._lock:
            last = self._last_triggered.get(key)
            if last is None or self.cooldown_seconds <= 0:
                return False, 0.0
            elapsed = now - last
            if elapsed < self.cooldown_seconds:
                return True, round(self.cooldown_seconds - elapsed, 3)
            return False, 0.0

    def reset(self, camera_id: Optional[str] = None) -> None:
        """Clear cooldown records for one camera or all cameras."""
        with self._lock:
            if camera_id is None:
                self._last_triggered.clear()
            else:
                cam = str(camera_id).strip()
                self._last_triggered = {
                    k: v for k, v in self._last_triggered.items() if k[0] != cam
                }
