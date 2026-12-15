"""
Detection orchestration service.

Coordinates video processing, model inference, result persistence,
and alert generation for uploaded videos.
"""

import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from ..models.model_utils import is_model_loaded, predict
    from ..models import two_stream_model
    from .alert_service import generate_alert
    from .video_processor import process_video
    from .two_stream_processor import preprocess_rgb_video, preprocess_flow_video
else:
    from config import Config
    from models.model_utils import is_model_loaded, predict
    import models.two_stream_model as two_stream_model
    from services.alert_service import generate_alert
    from services.video_processor import process_video
    from services.two_stream_processor import preprocess_rgb_video, preprocess_flow_video
logger = logging.getLogger(__name__)


def _results_dir() -> str:
    os.makedirs(Config.RESULTS_FOLDER, exist_ok=True)
    return Config.RESULTS_FOLDER


def _save_result(result: Dict) -> None:
    """Persist a detection result as a JSON file."""
    path = os.path.join(_results_dir(), f"{result['id']}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, default=str)


def _load_result(result_id: str) -> Optional[Dict]:
    """Load a single detection result by ID."""
    path = os.path.join(_results_dir(), f"{result_id}.json")
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def run_detection(video_path: str, filename: str) -> Dict[str, Any]:
    """
    Run the full detection pipeline on an uploaded video.

    Steps:
        1. Process video into frame sequences.
        2. Run model inference on each sequence.
        3. Aggregate predictions.
        4. Generate alerts for anomalies.
        5. Persist the result.

    Args:
        video_path: Absolute path to the saved video file.
        filename: Original filename.

    Returns:
        Detection result dictionary.
    """
    detection_id = str(uuid.uuid4())
    start_time = time.time()

    try:
        # Step 1 â€” video processing
        sequences, video_info = process_video(
            video_path,
            sequence_length=Config.SEQUENCE_LENGTH,
            image_size=Config.IMAGE_SIZE,
        )

        # Step 2 â€” inference
        raw_predictions = predict(sequences, Config.CLASS_LABELS)

        # Step 3 â€” aggregate (majority vote weighted by confidence)
        class_scores: Dict[str, float] = {lbl: 0.0 for lbl in Config.CLASS_LABELS}
        for pred in raw_predictions:
            for lbl, prob in pred["all_probabilities"].items():
                class_scores[lbl] += prob

        total_seqs = len(raw_predictions)
        avg_scores = {lbl: round(score / total_seqs, 4) for lbl, score in class_scores.items()}
        dominant_class = max(avg_scores, key=avg_scores.get)  # type: ignore[arg-type]
        dominant_confidence = avg_scores[dominant_class]

        predictions_summary: List[Dict[str, Any]] = [
            {"class": lbl, "confidence": score}
            for lbl, score in sorted(avg_scores.items(), key=lambda x: x[1], reverse=True)
        ]

        elapsed = round(time.time() - start_time, 3)

        result: Dict[str, Any] = {
            "id": detection_id,
            "filename": filename,
            "video_url": f"/uploads/{os.path.basename(video_path)}",
            "status": "completed",
            "model_loaded": is_model_loaded(),
            "dominant_class": dominant_class,
            "dominant_confidence": dominant_confidence,
            "predictions": predictions_summary,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "duration": elapsed,
            "frames_analyzed": video_info.get("frames_processed", 0),
            "sequences_analyzed": total_seqs,
            "video_info": video_info,
            "per_sequence_predictions": raw_predictions,
        }

        # Step 4 â€” alert generation
        if dominant_class in Config.ANOMALY_CLASSES and dominant_confidence > Config.CONFIDENCE_THRESHOLD:
            alert = generate_alert(
                detection_id=detection_id,
                detection_class=dominant_class,
                confidence=dominant_confidence,
                filename=filename,
            )
            result["alert_id"] = alert["id"]

        # Step 5 â€” persist
        _save_result(result)

        logger.info(
            "Detection %s completed in %.2fs â€” %s (%.2f)",
            detection_id, elapsed, dominant_class, dominant_confidence,
        )
        return result

    except Exception as exc:
        logger.error("Detection failed for %s: %s", filename, exc, exc_info=True)
        error_result: Dict[str, Any] = {
            "id": detection_id,
            "filename": filename,
            "status": "failed",
            "error": str(exc),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "duration": round(time.time() - start_time, 3),
        }
        _save_result(error_result)
        return error_result




def run_two_stream_detection(video_path: str, filename: str) -> Dict[str, Any]:
    """Run trained RGB + optical-flow Fight/NonFight video inference."""
    detection_id = str(uuid.uuid4())
    start_time = time.time()

    try:
        # Load weights on demand if application startup has not loaded them.
        if two_stream_model.RGB_MODEL is None or two_stream_model.FLOW_MODEL is None:
            models_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "models",
            )
            two_stream_model.load_two_stream_models(models_dir)

        config = two_stream_model.MODEL_CONFIG
        if not config:
            raise RuntimeError("Two-Stream model configuration is unavailable.")

        classes = list(config.get("classes", []))
        if len(classes) != 2 or "Fight" not in classes:
            raise ValueError(
                f"Unexpected Two-Stream classes: {classes}. Expected NonFight and Fight."
            )

        rgb_tensor = preprocess_rgb_video(video_path)
        flow_tensor = preprocess_flow_video(video_path)

        probabilities = two_stream_model.predict_two_stream(
            rgb_tensor, flow_tensor
        )
        probabilities = probabilities.mean(dim=0).cpu().numpy()

        if len(probabilities) != len(classes):
            raise ValueError("Model output count does not match configured classes.")

        all_probabilities = {
            label: round(float(probabilities[index]), 4)
            for index, label in enumerate(classes)
        }

        dominant_class = max(all_probabilities, key=all_probabilities.get)
        dominant_confidence = all_probabilities[dominant_class]

        predictions_summary = [
            {"class": label, "confidence": confidence}
            for label, confidence in sorted(
                all_probabilities.items(),
                key=lambda item: item[1],
                reverse=True,
            )
        ]

        elapsed = round(time.time() - start_time, 3)
        model_loaded = (
            two_stream_model.RGB_MODEL is not None
            and two_stream_model.FLOW_MODEL is not None
        )

        result = {
            "id": detection_id,
            "filename": filename,
            "video_url": f"/uploads/{os.path.basename(video_path)}",
            "status": "completed",
            "model": "Two-Stream PyTorch",
            "model_loaded": model_loaded,
            "experimental_preprocessing": True,
            "dominant_class": dominant_class,
            "dominant_confidence": dominant_confidence,
            "predictions": predictions_summary,
            "all_probabilities": all_probabilities,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "duration": elapsed,
            "frames_analyzed": 18,
            "sequences_analyzed": 3,
        }

        if (
            dominant_class == "Fight"
            and dominant_confidence > Config.CONFIDENCE_THRESHOLD
        ):
            alert = generate_alert(
                detection_id=detection_id,
                detection_class="Fight",
                confidence=dominant_confidence,
                filename=filename,
            )
            result["alert_id"] = alert["id"]

        _save_result(result)

        logger.info(
            "Two-Stream detection %s completed in %.2fs: %s (%.4f)",
            detection_id,
            elapsed,
            dominant_class,
            dominant_confidence,
        )
        return result

    except Exception as exc:
        logger.error(
            "Two-Stream detection failed for %s: %s",
            filename,
            exc,
            exc_info=True,
        )
        error_result = {
            "id": detection_id,
            "filename": filename,
            "status": "failed",
            "model": "Two-Stream PyTorch",
            "model_loaded": (
                two_stream_model.RGB_MODEL is not None
                and two_stream_model.FLOW_MODEL is not None
            ),
            "error": str(exc),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "duration": round(time.time() - start_time, 3),
        }
        _save_result(error_result)
        return error_result


NON_RESULT_FILES = {"alerts.json", "cameras.json", "training_metrics.json"}


def record_pose_detection(
    filename: str,
    detection_type: str,
    result: Dict[str, Any],
    duration: float,
) -> Dict[str, Any]:
    """Persist an experimental pose-based detection (Fall/Intrusion) in detection history."""
    detection_id = str(uuid.uuid4())
    detected_key = "fall_detected" if detection_type == "Fall" else "intrusion_detected"
    detected = bool(result.get(detected_key))
    dominant_class = detection_type if detected else "Normal Activity"

    record: Dict[str, Any] = {
        "id": detection_id,
        "filename": filename,
        "status": "completed",
        "model": result.get("model", "MediaPipe PoseLandmarker Lite"),
        "model_loaded": True,
        "experimental": True,
        "detection_type": detection_type,
        "dominant_class": dominant_class,
        "dominant_confidence": None,
        "predictions": [],
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duration": round(float(duration), 3),
        "frames_analyzed": result.get("frames_analyzed", 0),
        "sequences_analyzed": len(result.get("events", [])),
        "pose_events": result.get("events", []),
    }
    _save_result(record)
    return record


def get_all_results() -> List[Dict]:
    """Return all stored detection results, newest first."""
    results: List[Dict] = []
    results_dir = _results_dir()
    for fname in os.listdir(results_dir):
        if fname.endswith(".json") and fname not in NON_RESULT_FILES:
            path = os.path.join(results_dir, fname)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and "id" in data and "status" in data:
                    results.append(data)
            except Exception:
                continue
    results.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
    return results


def get_result(result_id: str) -> Optional[Dict]:
    """Get a single detection result by ID."""
    return _load_result(result_id)


def delete_result(result_id: str) -> bool:
    """Delete a detection result by ID. Returns True if deleted."""
    path = os.path.join(_results_dir(), f"{result_id}.json")
    if os.path.isfile(path):
        os.remove(path)
        logger.info("Deleted detection result %s", result_id)
        return True
    return False
