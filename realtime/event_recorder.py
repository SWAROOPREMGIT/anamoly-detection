"""
Event clip recorder for confirmed violence/anomaly alerts.

Saves `results/events/event_YYYYMMDD_HHMMSS.avi` ONLY when an alert is confirmed,
never on every positive frame/clip prediction.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class EventRecorder:
    """Writes buffered BGR frames to an AVI clip under `events_dir`."""

    def __init__(self, events_dir: Path, fps: float = 15.0) -> None:
        self.events_dir = Path(events_dir)
        self.fps = max(1.0, float(fps))

    def save_clip(
        self,
        frames_bgr: Sequence[np.ndarray],
        timestamp: Optional[datetime] = None,
    ) -> Optional[Path]:
        """
        Persist `frames_bgr` as `event_YYYYMMDD_HHMMSS.avi`.
        Appends a numeric suffix only if two distinct confirmed events occur within the same second.
        """
        if not frames_bgr:
            return None

        self.events_dir.mkdir(parents=True, exist_ok=True)
        dt = timestamp or datetime.now(timezone.utc)
        stem = f"event_{dt.strftime('%Y%m%d_%H%M%S')}"
        out_path = self.events_dir / f"{stem}.avi"
        counter = 1
        while out_path.exists():
            out_path = self.events_dir / f"{stem}_{counter}.avi"
            counter += 1

        height, width = frames_bgr[0].shape[:2]
        writer = None
        for codec in ("XVID", "MJPG", "mp4v"):
            fourcc = cv2.VideoWriter_fourcc(*codec)
            candidate = cv2.VideoWriter(str(out_path), fourcc, self.fps, (width, height))
            if candidate.isOpened():
                writer = candidate
                break
            candidate.release()

        if writer is None:
            logger.error("Could not initialize OpenCV VideoWriter for %s", out_path)
            return None

        try:
            for frame in frames_bgr:
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height))
                writer.write(frame)
        finally:
            writer.release()

        logger.info("Saved confirmed event clip (%d frames) to %s", len(frames_bgr), out_path)
        return out_path
