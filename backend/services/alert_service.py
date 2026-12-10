
"""
Alert generation and management service.

Alerts are stored in a single JSON file (results/alerts.json).
"""

import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

logger = logging.getLogger(__name__)

_ALERTS_LOCK = threading.Lock()


def _alerts_file_path() -> str:
    return os.path.join(Config.RESULTS_FOLDER, "alerts.json")


def _ensure_file() -> None:
    os.makedirs(Config.RESULTS_FOLDER, exist_ok=True)
    path = _alerts_file_path()

    if not os.path.isfile(path):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump([], fh)


def _load_alerts() -> List[Dict]:
    _ensure_file()
    path = _alerts_file_path()

    with open(path, "r", encoding="utf-8") as fh:
        try:
            data = json.load(fh)
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []


def _save_alerts(alerts: List[Dict]) -> None:
    _ensure_file()
    path = _alerts_file_path()
    tmp_path = f"{path}.tmp"

    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(alerts, fh, indent=2, default=str)

    os.replace(tmp_path, path)


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------

def generate_alert(
    detection_id: str,
    detection_class: str,
    confidence: Optional[float],
    filename: str,
    event_timestamp_seconds: Optional[float] = None,
    *,
    event_id: Optional[str] = None,
    camera_id: Optional[str] = None,
    source: Optional[str] = None,
    threshold: Optional[float] = None,
    consecutive_clips: Optional[int] = None,
    alert_status: str = "triggered",
    notification_status: Optional[Dict[str, Any]] = None,
    clip_path: Optional[str] = None,
    clip_status: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a structured alert and persist it atomically.

    Supports both uploaded-video detections and real-time incidents.
    Confidence may be None for uncalibrated detections.
    """

    resolved_id = event_id or str(uuid.uuid4())
    resolved_camera = camera_id or source or filename

    resolved_threshold = float(
        threshold
        if threshold is not None
        else Config.CONFIDENCE_THRESHOLD
    )

    if confidence is not None:
        confidence_value = round(float(confidence), 4)
        message = (
            f"{detection_class} detected with "
            f"{float(confidence):.1%} confidence in {filename}"
        )
    else:
        confidence_value = None
        message = (
            f"Possible {detection_class.lower()} detected "
            f"in {filename}"
        )

    alert: Dict[str, Any] = {
        "id": resolved_id,
        "event_id": resolved_id,
        "detection_id": detection_id,
        "type": detection_class,
        "anomaly_type": detection_class,
        "severity": Config.SEVERITY_MAP.get(
            detection_class, "low"
        ),
        "confidence": confidence_value,
        "threshold": round(resolved_threshold, 4),
        "consecutive_clips": (
            int(consecutive_clips)
            if consecutive_clips is not None
            else 1
        ),
        "camera_id": resolved_camera,
        "source": source or resolved_camera,
        "filename": filename,
        "alert_status": alert_status,
        "notification_status": notification_status or {},
        "clip_path": clip_path,
        "clip_status": (
            clip_status
            or ("recording" if clip_path else "none")
        ),
        "message": message,
        "acknowledged": False,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_timestamp_seconds": event_timestamp_seconds,
    }

    with _ALERTS_LOCK:
        alerts = _load_alerts()
        alerts.insert(0, alert)
        _save_alerts(alerts)

    logger.info(
        "Alert %s generated: %s (%s)",
        alert["id"],
        detection_class,
        alert["severity"],
    )

    return alert


def update_alert(
    alert_id: str,
    updates: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Update fields on an existing persisted alert."""

    with _ALERTS_LOCK:
        alerts = _load_alerts()

        for alert in alerts:
            if (
                alert.get("id") == alert_id
                or alert.get("event_id") == alert_id
            ):
                alert.update(updates)
                _save_alerts(alerts)
                return alert

    return None


def get_alerts(
    limit: int = 0,
    severity: Optional[str] = None,
) -> List[Dict]:
    """Retrieve alerts with optional filtering."""

    with _ALERTS_LOCK:
        alerts = _load_alerts()

    if severity:
        alerts = [
            alert for alert in alerts
            if alert.get("severity") == severity
        ]

    if limit > 0:
        alerts = alerts[:limit]

    return alerts


def get_alert(alert_id: str) -> Optional[Dict]:
    """Get a single alert by ID."""

    with _ALERTS_LOCK:
        alerts = _load_alerts()

    for alert in alerts:
        if (
            alert.get("id") == alert_id
            or alert.get("event_id") == alert_id
        ):
            return alert

    return None


def acknowledge_alert(alert_id: str) -> Optional[Dict]:
    """Mark an alert as acknowledged."""

    with _ALERTS_LOCK:
        alerts = _load_alerts()

        for alert in alerts:
            if (
                alert.get("id") == alert_id
                or alert.get("event_id") == alert_id
            ):
                alert["acknowledged"] = True
                alert["alert_status"] = "acknowledged"
                alert["acknowledged_at"] = (
                    datetime.now(timezone.utc).isoformat()
                )

                _save_alerts(alerts)

                logger.info("Alert %s acknowledged", alert_id)
                return alert

    return None


def delete_alert(alert_id: str) -> bool:
    """Delete an alert by ID."""

    with _ALERTS_LOCK:
        alerts = _load_alerts()
        original_len = len(alerts)

        alerts = [
            alert for alert in alerts
            if (
                alert.get("id") != alert_id
                and alert.get("event_id") != alert_id
            )
        ]

        if len(alerts) < original_len:
            _save_alerts(alerts)
            logger.info("Alert %s deleted", alert_id)
            return True

    return False


def get_alert_stats() -> Dict[str, Any]:
    """Compute aggregate alert statistics."""

    with _ALERTS_LOCK:
        alerts = _load_alerts()

    total = len(alerts)

    acknowledged = sum(
        1 for alert in alerts
        if alert.get("acknowledged")
    )

    unacknowledged = total - acknowledged

    severity_counts: Dict[str, int] = {
        "high": 0,
        "medium": 0,
        "low": 0,
    }

    type_counts: Dict[str, int] = {}

    for alert in alerts:
        severity = alert.get("severity", "low")
        severity_counts[severity] = (
            severity_counts.get(severity, 0) + 1
        )

        alert_type = alert.get("type", "Unknown")
        type_counts[alert_type] = (
            type_counts.get(alert_type, 0) + 1
        )

    return {
        "total": total,
        "acknowledged": acknowledged,
        "unacknowledged": unacknowledged,
        "by_severity": severity_counts,
        "by_type": type_counts,
    }
