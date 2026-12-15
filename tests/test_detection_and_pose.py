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
    assert list((tmp_path / "uploads").glob("*")) == []

    # Verify alert retrieval, acknowledgement, stats, and deletion
    alert_id = alert["id"]
    assert client.get("/api/alerts/").get_json()["total"] == 1
    assert client.put(f"/api/alerts/{alert_id}/acknowledge").status_code == 200
    stats = client.get("/api/alerts/stats").get_json()
    assert stats["acknowledged"] == 1
    assert stats["unacknowledged"] == 0
    assert client.delete(f"/api/alerts/{alert_id}").status_code == 200
    assert alert_service.get_alert(alert_id) is None
