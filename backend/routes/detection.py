
"""
Detection routes — video upload, processing, and result management.
"""

import logging
import os
from typing import Any, Dict

from flask import Blueprint, jsonify, request

from config import Config
from services.detection_service import (
    delete_result,
    get_all_results,
    get_result,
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
    Upload a video file and run Two-Stream detection.

    Expects multipart/form-data with a 'video' file field.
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

    original_filename = file.filename
    safe_filename = generate_unique_filename(original_filename)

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

    result: Dict[str, Any] = run_two_stream_detection(
        save_path,
        original_filename
    )

    status_code = (
        200 if result.get("status") == "completed" else 500
    )

    return jsonify(result), status_code



@detection_bp.route("/fall", methods=["POST"])
def detect_fall():
    """Upload a video and run experimental fall detection."""

    if "video" not in request.files:
        return jsonify({
            "error": "No video file provided. Use form field 'video'."
        }), 400

    file = request.files["video"]

    if not file.filename:
        return jsonify({"error": "Empty filename."}), 400

    if not allowed_file(file.filename, Config.ALLOWED_EXTENSIONS):
        return jsonify({
            "error": "Unsupported video file type."
        }), 400

    original_filename = file.filename
    safe_filename = generate_unique_filename(original_filename)

    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    save_path = os.path.join(Config.UPLOAD_FOLDER, safe_filename)

    try:
        file.save(save_path)
        result = analyze_fall_video(save_path)

        return jsonify({
            "status": "completed",
            "filename": original_filename,
            "detection_type": "Fall",
            "result": result
        }), 200

    except Exception:
        logger.exception("Fall detection failed.")

        return jsonify({
            "status": "failed",
            "error": "Fall detection could not process this video."
        }), 500

    finally:
        if os.path.isfile(save_path):
            try:
                os.remove(save_path)
                logger.info("Temporary fall-detection upload removed.")
            except OSError:
                logger.exception("Could not remove temporary upload.")


@detection_bp.route("/intrusion", methods=["POST"])
def detect_intrusion():
    """Upload a video and run experimental intrusion detection."""

    if "video" not in request.files:
        return jsonify({
            "error": "No video file provided. Use form field 'video'."
        }), 400

    file = request.files["video"]

    if not file.filename:
        return jsonify({"error": "Empty filename."}), 400

    if not allowed_file(file.filename, Config.ALLOWED_EXTENSIONS):
        return jsonify({
            "error": "Unsupported video file type."
        }), 400

    original_filename = file.filename
    safe_filename = generate_unique_filename(original_filename)

    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    save_path = os.path.join(Config.UPLOAD_FOLDER, safe_filename)

    try:
        file.save(save_path)

        result = analyze_intrusion_video(save_path)
        generated_alerts = []

        if result.get("intrusion_detected"):
            for event in result.get("events", []):
                alert = generate_alert(
    detection_id=generate_unique_filename("intrusion"),
    detection_class="Intrusion",
    confidence=None,
    filename=original_filename,
    event_timestamp_seconds=event.get("timestamp_seconds"),
)
                generated_alerts.append(alert)

        return jsonify({
            "status": "completed",
            "filename": original_filename,
            "detection_type": "Intrusion",
            "result": result,
            "alerts": generated_alerts
        }), 200

    except Exception:
        logger.exception("Intrusion detection failed.")

        return jsonify({
            "status": "failed",
            "error": "Intrusion detection could not process this video."
        }), 500

    finally:
        if os.path.isfile(save_path):
            try:
                os.remove(save_path)
                logger.info("Temporary intrusion-detection upload removed.")
            except OSError:
                logger.exception("Could not remove temporary upload.")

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
