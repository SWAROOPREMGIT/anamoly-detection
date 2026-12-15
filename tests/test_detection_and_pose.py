"""
Automated tests for Two-Stream upload detection, experimental MediaPipe
Fall/Intrusion pose detection, and alert persistence compatibility.
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backend.app import create_app
from backend.config import Config
from backend.models import two_stream_model
from backend.services import alert_service, fall_detection_service, intrusion_detection_service
from backend.services.detection_service import run_two_stream_detection


def _write_test_avi(path: Path, num_frames: int = 18, fps: float = 10.0) -> Path:
    writer = cv2.VideoWriter(
        str(path),
        cv2.CAP_OPENCV_MJPEG,
        cv2.VideoWriter_fourcc(*"MJPG"),
        fps,
        (128, 96),
    )
    assert writer.isOpened()
    try:
        for i in range(num_frames):
            frame = np.full((96, 128, 3), 30, dtype=np.uint8)
            cv2.rectangle(frame, (10 + i * 3, 20), (40 + i * 3, 60), (200, 180, 60), -1)
            writer.write(frame)
    finally:
        writer.release()
    return path


def _make_pose_landmarks(points_map: dict) -> list:
    # MediaPipe PoseLandmarker outputs 33 landmarks
    lms = [SimpleNamespace(x=0.1, y=0.1, visibility=0.1) for _ in range(33)]
    for idx, (x, y, vis) in points_map.items():
        lms[idx] = SimpleNamespace(x=x, y=y, visibility=vis)
    return lms


def test_two_stream_weights_load_and_upload_endpoint(tmp_path, monkeypatch):
    models_dir = BACKEND_DIR / "models"
    assert (models_dir / "rgb_model.pth").is_file()
    assert (models_dir / "flow_model.pth").is_file()
    assert (models_dir / "model_config.pth").is_file()

    info = two_stream_model.load_two_stream_models(str(models_dir))
    assert info["loaded"] is True
    assert info["classes"] == ["NonFight", "Fight"]

    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(tmp_path / "uploads"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))

    video_path = _write_test_avi(tmp_path / "synthetic_clip.avi", num_frames=18)
    result = run_two_stream_detection(str(video_path), "synthetic_clip.avi")
    assert result["status"] == "completed"
    assert result["model"] == "Two-Stream PyTorch"
    assert result["model_loaded"] is True
    assert result["dominant_class"] in ("NonFight", "Fight")
    assert sum(result["all_probabilities"].values()) == pytest.approx(1.0, abs=1e-3)

    app = create_app()
    client = app.test_client()

    sys_status = client.get("/api/system/status")
    assert sys_status.status_code == 200
    status_json = sys_status.get_json()
    assert status_json["two_stream_loaded"] is True
    assert status_json["model_loaded"] is True

    # Invalid model_mode rejected
    resp_bad = client.post(
        "/api/detection/upload",
        data={"video": (io.BytesIO(video_path.read_bytes()), "clip.avi"), "model_mode": "bad"},
        content_type="multipart/form-data",
    )
    assert resp_bad.status_code == 400

    # Valid upload with explicit two_stream mode
    resp_ok = client.post(
        "/api/detection/upload",
        data={"video": (io.BytesIO(video_path.read_bytes()), "clip.avi"), "model_mode": "two_stream"},
        content_type="multipart/form-data",
    )
    assert resp_ok.status_code == 200
    body = resp_ok.get_json()
    assert body["status"] == "completed"
    assert body["model"] == "Two-Stream PyTorch"


def test_fall_detection_validation_mocked_fall_and_cleanup(tmp_path, monkeypatch):
    assert os.path.isfile(fall_detection_service.MODEL_PATH)
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(tmp_path / "uploads"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))

    with pytest.raises(FileNotFoundError):
        fall_detection_service.analyze_fall_video(str(tmp_path / "missing.avi"))

    bad_video = tmp_path / "corrupt.avi"
    bad_video.write_bytes(b"not-a-valid-video")
    with pytest.raises(ValueError):
        fall_detection_service.analyze_fall_video(str(bad_video))

    # Synthetic non-person video runs real MediaPipe landmarker without detecting a fall
    blank_video = _write_test_avi(tmp_path / "blank.avi", num_frames=12, fps=10.0)
    blank_res = fall_detection_service.analyze_fall_video(str(blank_video))
    assert blank_res["fall_detected"] is False
    assert blank_res["experimental"] is True
    assert blank_res["frames_analyzed"] > 0

    # Mock PoseLandmarker to simulate a horizontal posture across >= 3 frames
    horizontal_lms = _make_pose_landmarks({
        11: (0.20, 0.70, 0.95),
        12: (0.22, 0.72, 0.95),
        23: (0.65, 0.75, 0.95),
        24: (0.67, 0.77, 0.95),
    })

    class FakeLandmarker:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def detect_for_video(self, mp_image, timestamp_ms):
            return SimpleNamespace(pose_landmarks=[horizontal_lms])

    app = create_app()
    client = app.test_client()

    # Corrupted upload returns 400
    resp_corrupt = client.post(
        "/api/detection/fall",
        data={"video": (io.BytesIO(b"corrupt"), "bad.mp4")},
        content_type="multipart/form-data",
    )
    assert resp_corrupt.status_code == 400
    assert list((tmp_path / "uploads").glob("*")) == []

    with patch.object(
        fall_detection_service.vision.PoseLandmarker,
        "create_from_options",
        return_value=FakeLandmarker(),
    ):
        resp_fall = client.post(
            "/api/detection/fall",
            data={"video": (io.BytesIO(blank_video.read_bytes()), "fall_test.avi")},
            content_type="multipart/form-data",
        )

    assert resp_fall.status_code == 200
    payload = resp_fall.get_json()
    assert payload["experimental"] is True
    assert payload["result"]["fall_detected"] is True
    assert len(payload["alerts"]) == 1
    alert = payload["alerts"][0]
    assert alert["confidence"] is None
    assert alert["event_timestamp_seconds"] is not None
    # Temporary upload must be cleaned up
    assert list((tmp_path / "uploads").glob("*")) == []


def test_intrusion_detection_validation_zone_mock_and_alert_lifecycle(tmp_path, monkeypatch):
    assert os.path.isfile(intrusion_detection_service.MODEL_PATH)
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(tmp_path / "uploads"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "INTRUSION_ZONE", (0.35, 0.25, 0.65, 0.95))

    with pytest.raises(FileNotFoundError):
        intrusion_detection_service.analyze_intrusion_video(str(tmp_path / "missing.avi"))

    sample_video = _write_test_avi(tmp_path / "zone.avi", num_frames=12, fps=5.0)

    # Invalid zone coordinates rejected
    monkeypatch.setattr(Config, "INTRUSION_ZONE", (0.8, 0.2, 0.4, 0.9))
    with pytest.raises(ValueError, match="INTRUSION_ZONE"):
        intrusion_detection_service.analyze_intrusion_video(str(sample_video))
    monkeypatch.setattr(Config, "INTRUSION_ZONE", (0.35, 0.25, 0.65, 0.95))

    # Mock PoseLandmarker placing person center inside zone (0.50, 0.55)
    inside_lms = _make_pose_landmarks({
        0: (0.50, 0.35, 0.95),
        11: (0.45, 0.45, 0.95),
        12: (0.55, 0.45, 0.95),
        23: (0.46, 0.65, 0.95),
        24: (0.54, 0.65, 0.95),
    })

    class FakeLandmarker:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def detect_for_video(self, mp_image, timestamp_ms):
            return SimpleNamespace(pose_landmarks=[inside_lms])

    app = create_app()
    client = app.test_client()

    with patch.object(
        intrusion_detection_service.vision.PoseLandmarker,
        "create_from_options",
        return_value=FakeLandmarker(),
    ):
        resp = client.post(
            "/api/detection/intrusion",
            data={"video": (io.BytesIO(sample_video.read_bytes()), "intrusion_test.avi")},
            content_type="multipart/form-data",
        )

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["experimental"] is True
    assert body["result"]["intrusion_detected"] is True
    # Duplicate suppression: staying inside zone across frames generates 1 event
    assert len(body["alerts"]) == 1
    alert = body["alerts"][0]
    assert alert["confidence"] is None
    assert alert["type"] == "Intrusion"
    assert body["result_id"] == alert["detection_id"]
    assert list((tmp_path / "uploads").glob("*")) == []

    # Verify linked detection history record exists
    hist_res = client.get(f"/api/detection/results/{body['result_id']}")
    assert hist_res.status_code == 200
    assert hist_res.get_json()["dominant_class"] == "Intrusion"

    # Verify alert retrieval, acknowledgement, stats, and deletion
    alert_id = alert["id"]
    assert client.get("/api/alerts/").get_json()["total"] == 1
    assert client.put(f"/api/alerts/{alert_id}/acknowledge").status_code == 200
    stats = client.get("/api/alerts/stats").get_json()
    assert stats["acknowledged"] == 1
    assert stats["unacknowledged"] == 0
    assert client.delete(f"/api/alerts/{alert_id}").status_code == 200
    assert alert_service.get_alert(alert_id) is None


def test_analytics_excludes_training_metrics_handles_nonfight_and_serves_evaluations(tmp_path, monkeypatch):
    import json

    results_dir = tmp_path / "results"
    results_dir.mkdir(parents=True)
    # Place training_metrics.json inside RESULTS_FOLDER; must NOT appear in results or summary
    (results_dir / "training_metrics.json").write_text(
        json.dumps({"dataset": "RWF-2000", "accuracy": 0.8}), encoding="utf-8"
    )
    # Place a Two-Stream NonFight result and a pose Intrusion result (confidence=None)
    (results_dir / "det-1.json").write_text(
        json.dumps({
            "id": "det-1",
            "filename": "patrol.avi",
            "status": "completed",
            "model_loaded": True,
            "dominant_class": "NonFight",
            "dominant_confidence": 0.91,
            "timestamp": "2026-12-15T06:00:00+00:00",
        }),
        encoding="utf-8",
    )
    (results_dir / "det-2.json").write_text(
        json.dumps({
            "id": "det-2",
            "filename": "zone.avi",
            "status": "completed",
            "model_loaded": True,
            "dominant_class": "Intrusion",
            "dominant_confidence": None,
            "timestamp": "2026-12-15T06:05:00+00:00",
        }),
        encoding="utf-8",
    )

    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(results_dir))
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(tmp_path / "uploads"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))

    app = create_app()
    client = app.test_client()

    list_resp = client.get("/api/detection/results")
    assert list_resp.status_code == 200
    assert list_resp.get_json()["total"] == 2

    summary = client.get("/api/analytics/summary").get_json()
    assert summary["total_videos"] == 2
    assert summary["total_anomalies"] == 1
    assert summary["normal_count"] == 1
    assert summary["detection_breakdown"]["NonFight"] == 1
    assert summary["detection_breakdown"]["Intrusion"] == 1

    perf = client.get("/api/analytics/performance").get_json()
    assert perf["total_detections"] == 2
    assert perf["average_confidence"] == pytest.approx(0.91, abs=1e-4)
    assert perf["class_distribution"]["NonFight"] == 1

    model_info = client.get("/api/analytics/model-info").get_json()
    assert model_info["name"] == "Two-Stream ResNet18"
    assert model_info["two_stream"]["loaded"] is True
    assert model_info["two_stream"]["fusion_weights"] == [0.3, 0.7]
    assert "intrusion_zone" in model_info

    # Test real evaluation reports from the project's actual validation CSV/JSONs
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(BACKEND_DIR / "results"))
    eval_resp = client.get("/api/analytics/evaluations")
    assert eval_resp.status_code == 200
    evals = eval_resp.get_json()["evaluations"]
    by_model = {item["model"]: item for item in evals}
    assert "two-stream" in by_model
    assert by_model["two-stream"]["samples"] == 50
    assert by_model["two-stream"]["metrics"]["accuracy"] == pytest.approx(0.88, abs=1e-4)
    assert "fall-pose" in by_model
    assert by_model["fall-pose"]["samples"] == 50
    assert by_model["fall-pose"]["metrics"]["recall"] == pytest.approx(0.92, abs=1e-4)
    assert "intrusion-pose" in by_model
    assert by_model["intrusion-pose"]["samples"] == 8


def test_intrusion_zone_get_and_update(monkeypatch):
    original_zone = Config.INTRUSION_ZONE
    app = create_app()
    client = app.test_client()

    try:
        res_get = client.get("/api/detection/intrusion/zone")
        assert res_get.status_code == 200
        assert "zone" in res_get.get_json()

        res_bad = client.put(
            "/api/detection/intrusion/zone",
            json={"x_min": 0.8, "y_min": 0.2, "x_max": 0.3, "y_max": 0.9},
        )
        assert res_bad.status_code == 400

        res_ok = client.put(
            "/api/detection/intrusion/zone",
            json={"x_min": 0.2, "y_min": 0.2, "x_max": 0.8, "y_max": 0.9},
        )
        assert res_ok.status_code == 200
        assert res_ok.get_json()["zone"] == {"x_min": 0.2, "y_min": 0.2, "x_max": 0.8, "y_max": 0.9}
    finally:
        monkeypatch.setattr(Config, "INTRUSION_ZONE", original_zone)
        Config.INTRUSION_ZONE = original_zone
