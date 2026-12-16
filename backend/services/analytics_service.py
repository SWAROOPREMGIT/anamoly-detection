"""
Analytics data computation service.

Aggregates detection results, alert data, and model information
into summary statistics consumed by the frontend dashboard.
"""

import csv
import json
import logging
import os
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from ..models.model_utils import get_model_info, is_model_loaded
    from ..models import two_stream_model
    from .alert_service import get_alert_stats
else:
    from config import Config
    from models.model_utils import get_model_info, is_model_loaded
    import models.two_stream_model as two_stream_model
    from services.alert_service import get_alert_stats

logger = logging.getLogger(__name__)

NON_RESULT_FILES = {"alerts.json", "cameras.json", "training_metrics.json"}


def _load_all_results() -> List[Dict]:
    """Load every detection-result JSON file from the results folder."""
    results: List[Dict] = []
    results_dir = Config.RESULTS_FOLDER
    if not os.path.isdir(results_dir):
        return results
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


def get_summary() -> Dict[str, Any]:
    """
    Overall detection statistics for the dashboard summary card.

    Returns dict with:
        total_videos, total_anomalies, detection_breakdown, recent_detections
    """
    results = _load_all_results()
    completed = [r for r in results if r.get("status") == "completed"]
    total_videos = len(completed)
    total_anomalies = sum(
        1 for r in completed
        if r.get("dominant_class") in Config.ANOMALY_CLASSES
    )

    breakdown: Dict[str, int] = {lbl: 0 for lbl in Config.CLASS_LABELS}
    breakdown.setdefault("NonFight", 0)
    for r in completed:
        cls = r.get("dominant_class")
        if cls:
            breakdown[cls] = breakdown.get(cls, 0) + 1

    recent = completed[:10]  # newest 10
    recent_detections = [
        {
            "id": r.get("id"),
            "filename": r.get("filename"),
            "class": r.get("dominant_class"),
            "confidence": r.get("dominant_confidence"),
            "timestamp": r.get("timestamp"),
        }
        for r in recent
    ]

    return {
        "total_videos": total_videos,
        "total_anomalies": total_anomalies,
        "normal_count": breakdown.get("Normal Activity", 0) + breakdown.get("NonFight", 0),
        "detection_breakdown": breakdown,
        "recent_detections": recent_detections,
        "alert_stats": get_alert_stats(),
    }


def get_timeline() -> Dict[str, Any]:
    """
    Detection timeline â€” detections grouped by date.

    Returns:
        {dates: [str], counts: [int], anomaly_counts: [int], details: {date: [...]}}
    """
    results = _load_all_results()
    daily: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"total": 0, "anomalies": 0, "items": []})

    for r in results:
        ts = r.get("timestamp", "")
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            date_str = dt.strftime("%Y-%m-%d")
        except Exception:
            date_str = "unknown"

        daily[date_str]["total"] += 1
        if r.get("dominant_class") in Config.ANOMALY_CLASSES:
            daily[date_str]["anomalies"] += 1
        daily[date_str]["items"].append({
            "id": r.get("id"),
            "class": r.get("dominant_class"),
            "confidence": r.get("dominant_confidence"),
            "timestamp": ts,
        })

    sorted_dates = sorted(daily.keys())
    return {
        "dates": sorted_dates,
        "counts": [daily[d]["total"] for d in sorted_dates],
        "anomaly_counts": [daily[d]["anomalies"] for d in sorted_dates],
        "details": {d: daily[d]["items"] for d in sorted_dates},
    }


def get_model_analytics() -> Dict[str, Any]:
    """Return status and configuration for both detection models and active serving summary."""

    convlstm_info = get_model_info(
        class_labels=Config.CLASS_LABELS,
        sequence_length=Config.SEQUENCE_LENGTH,
        image_size=Config.IMAGE_SIZE,
        num_channels=Config.NUM_CHANNELS,
    )

    config = two_stream_model.MODEL_CONFIG
    two_stream_loaded = (
        two_stream_model.RGB_MODEL is not None
        and two_stream_model.FLOW_MODEL is not None
    )

    two_stream_params: Optional[int] = None
    if two_stream_loaded:
        try:
            two_stream_params = int(
                sum(p.numel() for p in two_stream_model.RGB_MODEL.parameters())
                + sum(p.numel() for p in two_stream_model.FLOW_MODEL.parameters())
            )
        except Exception:
            two_stream_params = None

    two_stream_info = {
        "name": "Two-Stream ResNet18",
        "type": "Two-Stream RGB + Optical Flow (PyTorch)",
        "framework": "PyTorch",
        "loaded": two_stream_loaded,
        "device": str(two_stream_model.DEVICE),
        "rgb_loaded": two_stream_model.RGB_MODEL is not None,
        "flow_loaded": two_stream_model.FLOW_MODEL is not None,
        "classes": list(config.get("classes", [])) if config else [],
        "image_size": config.get("image_size") if config else None,
        "flow_channels": config.get("flow_channels") if config else None,
        "fusion_weights": list(config.get("fusion_weights", [])) if config else [],
        "total_parameters": two_stream_params,
    }

    if two_stream_loaded:
        active = {
            "name": two_stream_info["name"],
            "type": two_stream_info["type"],
            "loaded": True,
            "class_labels": two_stream_info["classes"],
            "sequence_length": 18,
            "image_size": two_stream_info["image_size"],
            "num_channels": 3,
            "total_parameters": two_stream_params,
            "active_mode": "two_stream",
        }
    else:
        active = {
            "name": convlstm_info["name"],
            "type": convlstm_info["type"],
            "loaded": convlstm_info["loaded"],
            "class_labels": convlstm_info["class_labels"],
            "sequence_length": Config.SEQUENCE_LENGTH,
            "image_size": Config.IMAGE_SIZE,
            "num_channels": Config.NUM_CHANNELS,
            "total_parameters": convlstm_info.get("total_parameters"),
            "active_mode": Config.MODEL_MODE,
        }

    x_min, y_min, x_max, y_max = Config.INTRUSION_ZONE
    return {
        **active,
        "convlstm": convlstm_info,
        "two_stream": two_stream_info,
        "intrusion_zone": {
            "x_min": float(x_min),
            "y_min": float(y_min),
            "x_max": float(x_max),
            "y_max": float(y_max),
        },
    }


def get_performance() -> Dict[str, Any]:
    """
    Compute performance metrics from detection history.

    Since we have no ground-truth labels the metrics reflect the
    distribution of detected classes and confidences.
    """
    results = _load_all_results()
    completed = [r for r in results if r.get("status") == "completed"]
    two_stream_loaded = (
        two_stream_model.RGB_MODEL is not None
        and two_stream_model.FLOW_MODEL is not None
    )
    if not completed:
        return {
            "total_detections": 0,
            "model_loaded": is_model_loaded() or two_stream_loaded,
            "average_confidence": 0.0,
            "class_distribution": {},
            "confidence_histogram": {},
            "note": "No detections available yet.",
        }

    confidences: List[float] = []
    class_dist: Dict[str, int] = {lbl: 0 for lbl in Config.CLASS_LABELS}
    class_dist.setdefault("NonFight", 0)
    conf_buckets: Dict[str, int] = {
        "0.0-0.2": 0, "0.2-0.4": 0, "0.4-0.6": 0, "0.6-0.8": 0, "0.8-1.0": 0,
    }

    for r in completed:
        cls = r.get("dominant_class", "Unknown")
        class_dist[cls] = class_dist.get(cls, 0) + 1
        conf = r.get("dominant_confidence")
        if not isinstance(conf, (int, float)):
            continue
        confidences.append(float(conf))
        if conf < 0.2:
            conf_buckets["0.0-0.2"] += 1
        elif conf < 0.4:
            conf_buckets["0.2-0.4"] += 1
        elif conf < 0.6:
            conf_buckets["0.4-0.6"] += 1
        elif conf < 0.8:
            conf_buckets["0.6-0.8"] += 1
        else:
            conf_buckets["0.8-1.0"] += 1

    avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0

    # Load training metrics if available
    training_metrics_path = os.path.join(Config.RESULTS_FOLDER, "training_metrics.json")
    training_data = None
    if os.path.isfile(training_metrics_path):
        try:
            with open(training_metrics_path, "r", encoding="utf-8") as fh:
                training_data = json.load(fh)
        except Exception:
            training_data = None

    return {
        "total_detections": len(completed),
        "model_loaded": is_model_loaded() or two_stream_loaded,
        "average_confidence": avg_conf,
        "class_distribution": class_dist,
        "confidence_histogram": conf_buckets,
        "training_metrics": training_data,
    }


def _binary_metrics(y_true: List[int], y_pred: List[int]) -> Dict[str, Any]:
    tn = sum(1 for a, p in zip(y_true, y_pred) if a == 0 and p == 0)
    fp = sum(1 for a, p in zip(y_true, y_pred) if a == 0 and p == 1)
    fn = sum(1 for a, p in zip(y_true, y_pred) if a == 1 and p == 0)
    tp = sum(1 for a, p in zip(y_true, y_pred) if a == 1 and p == 1)
    total = len(y_true)
    accuracy = (tn + tp) / total if total else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def _roc_from_scores(y_true: List[int], y_scores: List[float]) -> Dict[str, Any]:
    if not y_true or len(set(y_true)) < 2:
        return {"roc": [], "auc": None}
    thresholds = sorted(set(y_scores), reverse=True)
    thresholds = [1.01] + thresholds + [-0.01]
    positives = sum(y_true)
    negatives = len(y_true) - positives
    points = []
    for thresh in thresholds:
        tp = sum(1 for y, s in zip(y_true, y_scores) if y == 1 and s >= thresh)
        fp = sum(1 for y, s in zip(y_true, y_scores) if y == 0 and s >= thresh)
        points.append({
            "fpr": round(fp / negatives, 4),
            "tpr": round(tp / positives, 4),
        })
    points.sort(key=lambda pt: (pt["fpr"], pt["tpr"]))
    auc = 0.0
    for i in range(1, len(points)):
        dx = points[i]["fpr"] - points[i - 1]["fpr"]
        avg_y = (points[i]["tpr"] + points[i - 1]["tpr"]) / 2.0
        auc += dx * avg_y
    return {"roc": points, "auc": round(auc, 4)}


def _twostream_preds_report(
    csv_path: str,
    dataset_label: str,
    protocol_label: str,
    source_file: str,
) -> Optional[Dict[str, Any]]:
    """
    Build a genuine Two-Stream evaluation report from a prediction CSV whose
    columns are [path, label, p_fight]. Never fabricates metrics.
    label 0 = NonFight, label 1 = Fight; p_fight is the Fight probability.
    """
    if not os.path.isfile(csv_path):
        return None
    try:
        with open(csv_path, "r", newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if not rows:
            return None
        y_true: List[int] = []
        y_scores: List[float] = []
        for row in rows:
            y_true.append(1 if int(row["label"]) == 1 else 0)
            y_scores.append(float(row["p_fight"]))
        y_pred = [1 if score > 0.5 else 0 for score in y_scores]
        stats = _binary_metrics(y_true, y_pred)
        roc_info = _roc_from_scores(y_true, y_scores)
        metrics: Dict[str, float] = {
            "accuracy": stats["accuracy"],
            "precision": stats["precision"],
            "recall": stats["recall"],
            "f1": stats["f1"],
        }
        if roc_info["auc"] is not None:
            metrics["auc"] = roc_info["auc"]
        return {
            "version": 1,
            "model": "two-stream",
            "kind": "validation",
            "dataset": dataset_label,
            "split": "validation",
            "protocol": protocol_label,
            "samples": len(rows),
            "checkpoint": "rgb_model.pth + flow_model.pth",
            "metrics": metrics,
            "confusion": {
                "labels": ["NonFight", "Fight"],
                "counts": [
                    [stats["tn"], stats["fp"]],
                    [stats["fn"], stats["tp"]],
                ],
            },
            "roc": roc_info["roc"],
            "source_file": source_file,
        }
    except Exception as exc:
        logger.warning("Could not parse Two-Stream prediction CSV %s: %s", csv_path, exc)
        return None


def get_evaluation_reports() -> List[Dict[str, Any]]:
    """
    Build genuine evaluation reports directly from existing validation CSV/JSON files
    in Config.RESULTS_FOLDER. Never fabricates metrics.
    """
    reports: List[Dict[str, Any]] = []
    results_dir = Config.RESULTS_FOLDER

    # 1. Two-Stream 400-clip validation: 50:50 reference configuration
    ref_report = _twostream_preds_report(
        os.path.join(results_dir, "twostream_preds.csv"),
        "RWF-2000 (validation_400)",
        "50:50 RGB/Flow fusion at 0.5 (reference)",
        "twostream_preds.csv",
    )
    if ref_report:
        reports.append(ref_report)

    # 2. Two-Stream 400-clip validation: 30:70 production configuration
    prod_report = _twostream_preds_report(
        os.path.join(results_dir, "twostream_preds_3070.csv"),
        "RWF-2000 (validation_400)",
        "30:70 RGB/Flow fusion at 0.7 (production)",
        "twostream_preds_3070.csv",
    )
    if prod_report:
        reports.append(prod_report)

    # 3. Two-Stream 30:70 fusion validation from two_stream_all_streams_50.csv
    streams_csv = os.path.join(results_dir, "two_stream_all_streams_50.csv")
    if os.path.isfile(streams_csv):
        try:
            with open(streams_csv, "r", newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            if rows:
                y_true: List[int] = []
                y_pred: List[int] = []
                y_scores: List[float] = []
                for row in rows:
                    y_true.append(1 if row["actual"] == "Fight" else 0)
                    rgb_conf = float(row["rgb_confidence"])
                    rgb_fight = rgb_conf if row["rgb_prediction"] == "Fight" else 1.0 - rgb_conf
                    flow_conf = float(row["flow_confidence"])
                    flow_fight = flow_conf if row["flow_prediction"] == "Fight" else 1.0 - flow_conf
                    fused_fight = 0.3 * rgb_fight + 0.7 * flow_fight
                    y_scores.append(fused_fight)
                    y_pred.append(1 if fused_fight > 0.5 else 0)
                stats = _binary_metrics(y_true, y_pred)
                roc_info = _roc_from_scores(y_true, y_scores)
                metrics: Dict[str, float] = {
                    "accuracy": stats["accuracy"],
                    "precision": stats["precision"],
                    "recall": stats["recall"],
                    "f1": stats["f1"],
                }
                if roc_info["auc"] is not None:
                    metrics["auc"] = roc_info["auc"]
                reports.append({
                    "version": 1,
                    "model": "two-stream",
                    "kind": "validation",
                    "dataset": "RWF-2000 (validation_50)",
                    "split": "validation",
                    "protocol": "30:70 RGB/Flow weighted softmax fusion at 0.5",
                    "samples": len(rows),
                    "checkpoint": "rgb_model.pth + flow_model.pth",
                    "metrics": metrics,
                    "confusion": {
                        "labels": ["NonFight", "Fight"],
                        "counts": [
                            [stats["tn"], stats["fp"]],
                            [stats["fn"], stats["tp"]],
                        ],
                    },
                    "roc": roc_info["roc"],
                    "source_file": "two_stream_all_streams_50.csv",
                })
        except Exception as exc:
            logger.warning("Could not parse Two-Stream evaluation CSV: %s", exc)

    # 4. Fall Detection validation from fall_validation_50.csv
    fall_csv = os.path.join(results_dir, "fall_validation_50.csv")
    if os.path.isfile(fall_csv):
        try:
            with open(fall_csv, "r", newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            if rows:
                y_true = [1 if r["actual"] == "Fall" else 0 for r in rows]
                y_pred = [1 if r["predicted"] == "Fall" else 0 for r in rows]
                stats = _binary_metrics(y_true, y_pred)
                reports.append({
                    "version": 1,
                    "model": "fall-pose",
                    "kind": "validation",
                    "dataset": "Fall Validation Set (50 clips)",
                    "split": "validation",
                    "protocol": "MediaPipe PoseLandmarker Lite (torso angle >= 55 deg OR hip drop >= 0.08, 3 frames)",
                    "samples": len(rows),
                    "checkpoint": "pose_landmarker_lite.task",
                    "metrics": {
                        "accuracy": stats["accuracy"],
                        "precision": stats["precision"],
                        "recall": stats["recall"],
                        "f1": stats["f1"],
                    },
                    "confusion": {
                        "labels": ["No_Fall", "Fall"],
                        "counts": [
                            [stats["tn"], stats["fp"]],
                            [stats["fn"], stats["tp"]],
                        ],
                    },
                    "roc": [],
                    "source_file": "fall_validation_50.csv",
                })
        except Exception as exc:
            logger.warning("Could not parse Fall validation CSV: %s", exc)

    # 5. Intrusion Detection validation from intrusion_validation_results.json (if available)
    intrusion_json = os.path.join(results_dir, "intrusion_validation_results.json")
    if os.path.isfile(intrusion_json):
        try:
            with open(intrusion_json, "r", encoding="utf-8") as fh:
                idata = json.load(fh)
            rows = idata.get("results", [])
            if rows:
                y_true = [1 if r["expected_intrusion"] else 0 for r in rows]
                y_pred = [1 if r["actual_intrusion"] else 0 for r in rows]
                stats = _binary_metrics(y_true, y_pred)
                reports.append({
                    "version": 1,
                    "model": "intrusion-pose",
                    "kind": "validation",
                    "dataset": idata.get("dataset", "Local Sample Clips"),
                    "split": "validation",
                    "protocol": idata.get("protocol", "MediaPipe PoseLandmarker Lite restricted-zone center check"),
                    "samples": len(rows),
                    "checkpoint": "pose_landmarker_lite.task",
                    "metrics": {
                        "accuracy": stats["accuracy"],
                        "precision": stats["precision"],
                        "recall": stats["recall"],
                        "f1": stats["f1"],
                    },
                    "confusion": {
                        "labels": ["No Intrusion", "Intrusion"],
                        "counts": [
                            [stats["tn"], stats["fp"]],
                            [stats["fn"], stats["tp"]],
                        ],
                    },
                    "roc": [],
                    "source_file": "intrusion_validation_results.json",
                })
        except Exception as exc:
            logger.warning("Could not parse Intrusion validation JSON: %s", exc)

    # 6. Saved v1 evaluation exports (for example the 400-clip Two-Stream validation).
    if os.path.isdir(results_dir):
        for fname in sorted(os.listdir(results_dir)):
            if not fname.endswith("_evaluation.json"):
                continue
            try:
                with open(os.path.join(results_dir, fname), "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except Exception as exc:
                logger.warning("Could not parse evaluation JSON %s: %s", fname, exc)
                continue
            if not isinstance(data, dict) or data.get("version") != 1:
                continue
            if data.get("kind") not in ("validation", "synthetic") or not data.get("metrics"):
                continue
            if any(
                report.get("model") == data.get("model")
                and report.get("kind") == data.get("kind")
                and report.get("dataset") == data.get("dataset")
                for report in reports
            ):
                continue
            report = dict(data)
            report.setdefault("source_file", fname)
            reports.append(report)

    return reports
