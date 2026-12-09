
"""
Alert generation and management service.

Alerts are stored in a single JSON file (results/alerts.json).
"""

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config

logger = logging.getLogger(__name__)

_ALERTS_FILE: str = os.path.join(Config.RESULTS_FOLDER, "alerts.json")


def _ensure_file() -> None:
    os.makedirs(Config.RESULTS_FOLDER, exist_ok=True)

    if not os.path.isfile(_ALERTS_FILE):
        with open(_ALERTS_FILE, "w", encoding="utf-8") as fh:
            json.dump([], fh)


def _load_alerts() -> List[Dict]:
    _ensure_file()

    with open(_ALERTS_FILE, "r", encoding="utf-8") as fh:
        try:
            return json.load(fh)
        except json.JSONDecodeError:
            return []


def _save_alerts(alerts: List[Dict]) -> None:
    _ensure_file()

    with open(_ALERTS_FILE, "w", encoding="utf-8") as fh:
        json.dump(alerts, fh, indent=2, default=str)


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------

def generate_alert(
    detection_id: str,
    detection_class: str,
    confidence: Optional[float],
    filename: str,
    event_timestamp_seconds: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Create a new alert and persist it.

    Args:
        detection_id: ID of the detection that triggered the alert.
        detection_class: Predicted class label.
        confidence: Prediction confidence, or None if uncalibrated.
        filename: Original video filename.
        event_timestamp_seconds: Optional event time within the video.

    Returns:
        The newly created alert dictionary.
    """

    if confidence is not None:
        message = (
            f"{detection_class} detected with "
            f"{confidence:.1%} confidence in {filename}"
        )
        confidence_value = round(confidence, 4)
    else:
        message = (
            f"Possible {detection_class.lower()} detected in {filename}"
        )
        confidence_value = None

    alert: Dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "detection_id": detection_id,
        "type": detection_class,
        "severity": Config.SEVERITY_MAP.get(
            detection_class, "low"
        ),
        "confidence": confidence_value,
        "filename": filename,
        "message": message,
        "acknowledged": False,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_timestamp_seconds": event_timestamp_seconds,
    }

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


def get_alerts(
    limit: int = 0,
    severity: Optional[str] = None,
) -> List[Dict]:
    """Retrieve alerts with optional filtering."""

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

    for alert in _load_alerts():
        if alert["id"] == alert_id:
            return alert

    return None


def acknowledge_alert(alert_id: str) -> Optional[Dict]:
    """Mark an alert as acknowledged."""

    alerts = _load_alerts()

    for alert in alerts:
        if alert["id"] == alert_id:
            alert["acknowledged"] = True
            alert["acknowledged_at"] = (
                datetime.now(timezone.utc).isoformat()
            )

            _save_alerts(alerts)

            logger.info("Alert %s acknowledged", alert_id)
            return alert

    return None


def delete_alert(alert_id: str) -> bool:
    """Delete an alert by ID."""

    alerts = _load_alerts()
    original_len = len(alerts)

    alerts = [
        alert for alert in alerts
        if alert["id"] != alert_id
    ]

    if len(alerts) < original_len:
        _save_alerts(alerts)
        logger.info("Alert %s deleted", alert_id)
        return True

    return False


def get_alert_stats() -> Dict[str, Any]:
    """Compute aggregate alert statistics."""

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
