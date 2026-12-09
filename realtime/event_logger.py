"""
CSV event logger for confirmed real-time security alerts.

Appends rows to `results/event_logs.csv` with exact columns:
timestamp, event_type, confidence, camera_id, model_name, clip_path, alert_status
"""

from __future__ import annotations

import csv
import threading
from dataclasses import dataclass
from pathlib import Path


@dataclass
class EventLogEntry:
    """Single confirmed alert record written to the CSV event log."""

    timestamp: str
    event_type: str
    confidence: float
    camera_id: str
    model_name: str
    clip_path: str
    alert_status: str


class EventLogger:
    """Thread-safe append-only CSV logger for confirmed detection events."""

    FIELDNAMES = [
        "timestamp",
        "event_type",
        "confidence",
        "camera_id",
        "model_name",
        "clip_path",
        "alert_status",
    ]

    def __init__(self, csv_path: Path) -> None:
        self.csv_path = Path(csv_path)
        self._lock = threading.Lock()

    def log(self, entry: EventLogEntry) -> None:
        """Append `entry` to the CSV log, writing headers only if file is new/empty."""
        with self._lock:
            self.csv_path.parent.mkdir(parents=True, exist_ok=True)
            needs_header = (not self.csv_path.exists()) or (self.csv_path.stat().st_size == 0)
            with open(self.csv_path, "a", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=self.FIELDNAMES)
                if needs_header:
                    writer.writeheader()
                writer.writerow(
                    {
                        "timestamp": entry.timestamp,
                        "event_type": entry.event_type,
                        "confidence": f"{entry.confidence:.4f}",
                        "camera_id": entry.camera_id,
                        "model_name": entry.model_name,
                        "clip_path": entry.clip_path,
                        "alert_status": entry.alert_status,
                    }
                )
