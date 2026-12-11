"""
Live monitoring / streaming routes.

Provides endpoints to start/stop live camera monitoring, query live status,
stream detection results via SSE (/api/live/feed), stream live camera frames
with overlay via MJPEG (/api/live/video_feed), and stop active alarms.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, Generator

from flask import Blueprint, Response, jsonify, request

if __package__ and __package__.startswith("backend."):
    from ..models.adapters import ModelNotReadyError
    from ..services.live_pipeline import LivePipeline
else:
    from models.adapters import ModelNotReadyError
    from services.live_pipeline import LivePipeline

logger = logging.getLogger(__name__)

live_bp = Blueprint("live", __name__, url_prefix="/api/live")

# Module-level singleton pipeline (imported as _monitor by backend/app.py)
_monitor = LivePipeline()


def get_live_monitor() -> LivePipeline:
    return _monitor


@live_bp.route("/start", methods=["POST"])
def start_monitoring():
    """
    Start live monitoring on a camera source.

    JSON body:
        source (str): Webcam index ("0") or RTSP URL.
        camera_id (str, optional): Logical camera identifier.
        model_mode (str, optional): "dummy" | "convlstm" | "r3d18" | "two_stream".
        dummy_scenario (str, optional): Deterministic scenario for dummy mode.
    """
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    source = data.get("source", "0")
    if source is None or str(source).strip() == "":
        return jsonify({"error": "'source' must be a non-empty webcam index or RTSP URL."}), 400

    if _monitor.active:
        return jsonify({"error": "Live monitoring is already active.", "status": "active"}), 409

    try:
        success = _monitor.start(
            source,
            camera_id=data.get("camera_id"),
            model_mode=data.get("model_mode"),
            dummy_scenario=data.get("dummy_scenario"),
            confidence_threshold=data.get("confidence_threshold"),
            consecutive_clips_required=data.get("consecutive_clips_required"),
            sequence_length=data.get("sequence_length"),
            window_shift=data.get("window_shift"),
            cooldown_seconds=data.get("cooldown_seconds"),
        )
    except ModelNotReadyError as exc:
        return jsonify({"error": str(exc), "status": "model_not_ready"}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        logger.error("Failed to start live monitoring: %s", exc, exc_info=True)
        return jsonify({"error": "Failed to start monitoring."}), 500

    if success:
        status = _monitor.get_status()
        return jsonify({
            "message": "Live monitoring started.",
            "source": str(source),
            "camera_id": status.get("camera_id"),
            "model_mode": status.get("model_mode"),
            "is_dummy": status.get("is_dummy"),
            "status": "active",
        }), 200
    return jsonify({"error": "Failed to start monitoring."}), 500


@live_bp.route("/stop", methods=["POST"])
def stop_monitoring():
    """Stop the active live monitoring session gracefully."""
    if not _monitor.active:
        return jsonify({"message": "No active monitoring session.", "status": "inactive"}), 200

    _monitor.stop()
    return jsonify({"message": "Live monitoring stopped.", "status": "inactive"}), 200


@live_bp.route("/status", methods=["GET"])
def monitoring_status():
    """Return current live monitoring, camera connection, and alert status."""
    return jsonify(_monitor.get_status()), 200


@live_bp.route("/alarm/stop", methods=["POST"])
def stop_alarm():
    """Stop and reset any active audible alarm."""
    _monitor.stop_alarm()
    return jsonify({"message": "Audible alarm stopped.", "alarm_active": False}), 200


@live_bp.route("/feed", methods=["GET"])
def live_feed():
    """
    SSE stream for live detection results and status updates.
    """

    def event_stream() -> Generator[str, None, None]:
        while _monitor.active:
            results = _monitor.pop_results()
            for r in results:
                yield f"data: {json.dumps(r)}\n\n"
            if not results:
                status = _monitor.get_status()
                heartbeat = {
                    "heartbeat": True,
                    "camera_status": status.get("camera_status"),
                    "detection_status": status.get("detection_status"),
                    "alert_status": status.get("alert_status"),
                    "confirmed_anomaly": status.get("confirmed_anomaly"),
                    "frame_count": status.get("frame_count"),
                }
                yield f"data: {json.dumps(heartbeat)}\n\n"
            time.sleep(0.35)
        for r in _monitor.pop_results():
            yield f"data: {json.dumps(r)}\n\n"
        yield f"data: {json.dumps({'status': 'stopped'})}\n\n"

    return Response(
        event_stream(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@live_bp.route("/video_feed", methods=["GET"])
def live_video_feed():
    """MJPEG stream of the live camera feed with detection overlay."""

    def mjpeg_stream() -> Generator[bytes, None, None]:
        while _monitor.active:
            jpeg = _monitor.get_annotated_jpeg()
            if jpeg is not None:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                )
            time.sleep(0.08)

    return Response(
        mjpeg_stream(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
        },
    )


@live_bp.route("/snapshot", methods=["GET"])
def live_snapshot():
    """Return a single annotated JPEG frame for polling fallback."""
    jpeg = _monitor.get_annotated_jpeg()
    if jpeg is None:
        return jsonify({"error": "No live frame available yet."}), 404
    return Response(jpeg, mimetype="image/jpeg")
