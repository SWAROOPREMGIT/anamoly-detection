"""
On-screen OpenCV HUD overlay for real-time surveillance monitoring.

Displays status without obscuring the central camera view:
- Top compact translucent status bar (classification, fight confidence, alert state)
- Bottom compact telemetry strip (model name, FPS / latency, camera status, timestamp)
- Clear visual state badges: NORMAL ACTIVITY, FIGHT DETECTED, ALERT GENERATED
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import cv2
import numpy as np

from realtime.alert_manager import AlertDecision
from realtime.camera import CameraStatus
from realtime.inference import PredictionResult


def render_overlay(
    frame_bgr: np.ndarray,
    prediction: Optional[PredictionResult],
    decision: Optional[AlertDecision],
    camera_status: CameraStatus,
    fps: float,
    alert_banner_active: bool = False,
) -> np.ndarray:
    """Render compact, non-obstructive telemetry HUD onto `frame_bgr`."""
    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]

    # Determine visual state banner
    if alert_banner_active or (decision and decision.status_label == "ALERT_GENERATED"):
        headline = "ALERT GENERATED"
        accent = (40, 40, 240)  # Red (BGR)
        alert_text = "ALERT SENT"
    elif decision and decision.is_positive:
        headline = "FIGHT DETECTED"
        accent = (0, 165, 255)  # Amber/Orange (BGR)
        if decision.in_cooldown:
            alert_text = f"COOLDOWN {decision.cooldown_remaining_seconds:.0f}s"
        else:
            alert_text = f"VERIFYING {decision.consecutive_count}/{decision.required_consecutive}"
    elif prediction and prediction.predicted_class == "Fight":
        headline = "FIGHT DETECTED"
        accent = (0, 165, 255)
        alert_text = "BELOW THRESHOLD"
    else:
        headline = "NORMAL ACTIVITY"
        accent = (70, 200, 90)  # Green (BGR)
        if decision and decision.in_cooldown:
            alert_text = f"COOLDOWN {decision.cooldown_remaining_seconds:.0f}s"
        else:
            alert_text = "IDLE"

    # Translucent top bar (compact height so center feed remains clear)
    top_h = 54
    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (w, top_h), (12, 16, 26), -1)
    cv2.rectangle(overlay, (0, h - 28), (w, h), (12, 16, 26), -1)
    cv2.addWeighted(overlay, 0.72, canvas, 0.28, 0, canvas)

    if alert_banner_active:
        cv2.rectangle(canvas, (2, 2), (w - 3, h - 3), accent, 3)

    pred_cls = prediction.predicted_class if prediction else "BUFFERING"
    fight_conf = prediction.fight_confidence if prediction else 0.0
    model_name = prediction.model_name if prediction else "Initializing"
    latency_ms = prediction.latency_ms if prediction else 0.0

    # Top-left: State badge + class + fight confidence
    cv2.putText(
        canvas,
        f"{headline} | CLS: {pred_cls} | FIGHT: {fight_conf:.1%}",
        (12, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.54,
        accent,
        2,
        cv2.LINE_AA,
    )

    # Top-left sub-line: Alert state
    cv2.putText(
        canvas,
        f"ALERT: {alert_text}",
        (12, 43),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42,
        (220, 230, 242),
        1,
        cv2.LINE_AA,
    )

    # Top-right: Confidence meter bar
    bar_w = min(130, max(70, w // 5))
    bar_x = w - bar_w - 12
    cv2.rectangle(canvas, (bar_x, 14), (bar_x + bar_w, 28), (45, 52, 66), -1)
    fill_w = int(bar_w * max(0.0, min(1.0, fight_conf)))
    cv2.rectangle(canvas, (bar_x, 14), (bar_x + fill_w, 28), accent, -1)

    # Bottom strip: Model, FPS/Latency, Camera Status, UTC Time
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    bottom_left = f"{model_name} | {fps:4.1f} FPS ({latency_ms:.1f}ms)"
    cv2.putText(
        canvas,
        bottom_left,
        (12, h - 9),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.40,
        (195, 210, 225),
        1,
        cv2.LINE_AA,
    )

    cam_color = (70, 200, 90) if camera_status == CameraStatus.CONNECTED else (0, 165, 255)
    cam_text = f"CAM:{camera_status.value} | {ts}"
    (tw, _), _ = cv2.getTextSize(cam_text, cv2.FONT_HERSHEY_SIMPLEX, 0.40, 1)
    cv2.putText(
        canvas,
        cam_text,
        (max(12, w - tw - 12), h - 9),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.40,
        cam_color,
        1,
        cv2.LINE_AA,
    )

    return canvas
