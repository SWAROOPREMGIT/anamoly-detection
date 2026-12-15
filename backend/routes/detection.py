
"""
Detection routes â€” video upload, processing, and result management.
"""

import logging
import os
import time
from typing import Any, Dict

from flask import Blueprint, jsonify, request

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from ..models import two_stream_model
    from ..models.model_utils import is_model_loaded
    from ..services.detection_service import (
        delete_result,
        get_all_results,
        get_result,
        record_pose_detection,
        run_detection,
        run_two_stream_detection,
    )
    from ..services.fall_detection_service import analyze_fall_video
    from ..services.intrusion_detection_service import analyze_intrusion_video
    from ..services.alert_service import generate_alert
    from ..utils.helpers import allowed_file, generate_unique_filename
else:
    from config import Config
    import models.two_stream_model as two_stream_model
    from models.model_utils import is_model_loaded
    from services.detection_service import (
        delete_result,
        get_all_results,
        get_result,
        record_pose_detection,
        run_detection,
        run_two_stream_detection,
    )
    from services.fall_detection_service import analyze_fall_video
    from services.intrusion_detection_service import analyze_intrusion_video
    from services.alert_service import generate_alert
    from utils.helpers import allowed_file, generate_unique_filename

logger = logging.getLogger(__name__)

detection_bp = Blueprint(
    "detection",
    __name__,
    url_prefix="/api/detection"
)


@detection_bp.route("/upload", methods=["POST"])
def upload_video():
    """
    Upload a video file and run anomaly detection.

    Supports model_mode="convlstm" or model_mode="two_stream". Defaults to
    "two_stream" when ConvLSTM is unavailable and Two-Stream weights are loaded.
    """
    if "video" not in request.files:
        return jsonify({
            "error": "No video file provided. Use form field 'video'."
        }), 400

    file = request.files["video"]

    if not file.filename:
        return jsonify({"error": "Empty filename."}), 400

    if not allowed_file(file.filename, Config.ALLOWED_EXTENSIONS):
        return jsonify({
            "error": (
                f"File type not allowed. Accepted: "
                f"{', '.join(sorted(Config.ALLOWED_EXTENSIONS))}"
            )
        }), 400

    raw_mode = request.form.get("model_mode")
    if raw_mode is None or not raw_mode.strip():
        two_stream_ready = (
            two_stream_model.RGB_MODEL is not None
            and two_stream_model.FLOW_MODEL is not None
        )
        model_mode = "two_stream" if (not is_model_loaded() and two_stream_ready) else "convlstm"
    else:
        model_mode = raw_mode.strip().lower()
    if model_mode not in {"convlstm", "two_stream"}:
        return jsonify({
            "error": "Invalid model_mode. Choose 'convlstm' or 'two_stream'."
        }), 400

    original_filename: str = file.filename
    safe_filename: str = generate_unique_filename(original_filename)

    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    save_path = os.path.join(Config.UPLOAD_FOLDER, safe_filename)

    try:
        file.save(save_path)
        logger.info("Video saved: %s", save_path)
    except Exception:
        logger.exception("Failed to save uploaded file.")
        return jsonify({
            "error": "Failed to save the uploaded file."
        }), 500

    # Run detection pipeline
    if model_mode == "two_stream":
        result: Dict[str, Any] = run_two_stream_detection(
            save_path, original_filename
        )
    else:
        result = run_detection(save_path, original_filename)
    status_code = 200 if result.get("status") == "completed" else 500
    return jsonify(result), status_code


def _run_pose_detection(file, detection_type, detector):
    """Run an experimental pose-based detector on an uploaded video."""
    if not file.filename:
        return jsonify({"error": "Empty filename."}), 400

    if not allowed_file(file.filename, Config.ALLOWED_EXTENSIONS):
        return jsonify({
            "error": "Unsupported video format.",
            "accepted": sorted(Config.ALLOWED_EXTENSIONS),
        }), 400

    original_filename = file.filename
    safe_filename = generate_unique_filename(original_filename)

    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    save_path = os.path.join(Config.UPLOAD_FOLDER, safe_filename)

    try:
        start_time = time.time()
        file.save(save_path)
        result = detector(save_path)
        elapsed = round(time.time() - start_time, 3)

        record = record_pose_detection(
            filename=original_filename,
            detection_type=detection_type,
            result=result,
            duration=elapsed,
        )
        detection_id = record["id"]

        detected_key = (
            "fall_detected" if detection_type == "Fall"
            else "intrusion_detected"
        )

        generated_alerts = []
        if result.get(detected_key):
            events = result.get("events", []) or [{}]

            for event in events:
                alert = generate_alert(
                    detection_id=detection_id,
                    detection_class=detection_type,
                    confidence=None,
                    filename=original_filename,
                    source="uploaded_video",
                    event_timestamp_seconds=event.get("timestamp_seconds"),
                )
                generated_alerts.append(alert)

        return jsonify({
            "status": "completed",
            "result_id": detection_id,
            "filename": original_filename,
            "detection_type": detection_type,
            "result": result,
            "alerts": generated_alerts,
            "experimental": True,
        }), 200

    except ValueError as exc:
        logger.warning("%s detection rejected video: %s", detection_type, exc)
        return jsonify({
            "status": "failed",
            "error": str(exc),
        }), 400

    except Exception:
        logger.exception("%s detection failed.", detection_type)
        return jsonify({
            "status": "failed",
            "error": f"{detection_type} detection could not process this video.",
        }), 500

    finally:
        if os.path.isfile(save_path):
            try:
                os.remove(save_path)
            except OSError:
                logger.exception("Could not remove temporary upload.")


@detection_bp.route("/fall", methods=["POST"])
def detect_fall():
    """Run experimental pose-based fall detection."""
    if "video" not in request.files:
        return jsonify({
            "error": "No video file provided. Use form field 'video'."
        }), 400

    return _run_pose_detection(
        request.files["video"],
        "Fall",
        analyze_fall_video,
    )


@detection_bp.route("/intrusion", methods=["POST"])
def detect_intrusion():
    """Run experimental restricted-zone intrusion detection."""
    if "video" not in request.files:
        return jsonify({
            "error": "No video file provided. Use form field 'video'."
        }), 400

    return _run_pose_detection(
        request.files["video"],
        "Intrusion",
        analyze_intrusion_video,
    )


def _zone_dict() -> Dict[str, float]:
    x_min, y_min, x_max, y_max = Config.INTRUSION_ZONE
    return {
        "x_min": float(x_min),
        "y_min": float(y_min),
        "x_max": float(x_max),
        "y_max": float(y_max),
    }


@detection_bp.route("/intrusion/zone", methods=["GET"])
def get_intrusion_zone():
    """Return the active normalized restricted zone coordinates."""
    return jsonify({"zone": _zone_dict()}), 200


@detection_bp.route("/intrusion/zone", methods=["PUT"])
def update_intrusion_zone():
    """Update the active normalized restricted zone coordinates."""
    data = request.get_json(silent=True) or {}
    source = data.get("zone") if isinstance(data.get("zone"), dict) else data
    try:
        x_min = float(source["x_min"])
        y_min = float(source["y_min"])
        x_max = float(source["x_max"])
        y_max = float(source["y_max"])
    except (KeyError, TypeError, ValueError):
        return jsonify({
            "error": "Provide numeric x_min, y_min, x_max, and y_max coordinates."
        }), 400

    if not (0.0 <= x_min < x_max <= 1.0 and 0.0 <= y_min < y_max <= 1.0):
        return jsonify({
            "error": "Zone coordinates must satisfy 0 <= x_min < x_max <= 1 and 0 <= y_min < y_max <= 1."
        }), 400

    Config.INTRUSION_ZONE = (
        round(x_min, 4),
        round(y_min, 4),
        round(x_max, 4),
        round(y_max, 4),
    )
    return jsonify({"message": "Intrusion zone updated.", "zone": _zone_dict()}), 200

@detection_bp.route("/results", methods=["GET"])
def list_results():
    """Return all detection results."""
    results = get_all_results()

    return jsonify({
        "results": results,
        "total": len(results)
    }), 200


@detection_bp.route("/results/<result_id>", methods=["GET"])
def get_single_result(result_id: str):
    """Return a specific detection result by ID."""
    result = get_result(result_id)

    if result is None:
        return jsonify({
            "error": "Detection result not found."
        }), 404

    return jsonify(result), 200


@detection_bp.route("/results/<result_id>", methods=["DELETE"])
def delete_single_result(result_id: str):
    """Delete a detection result."""
    if delete_result(result_id):
        return jsonify({
            "message": f"Result {result_id} deleted."
        }), 200

    return jsonify({
        "error": "Detection result not found."
    }), 404
