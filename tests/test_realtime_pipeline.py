"""
Automated tests for Abhishek's Real-Time Anomaly Detection and Alert Module.

Covers:
    1. Camera capture initialization (USB webcam & RTSP)
    2. Camera disconnection & reconnection handling
    3. Frame buffer synchronization & backpressure
    4. 16-frame sequence creation
    5. 8-frame sliding-window movement
    6. Deterministic dummy classifier predictions
    7. Consecutive threshold validation
    8. Counter reset after negative prediction / stop
    9. Alert cooldown (including thread safety)
   10. Email notification with mocked SMTP
   11. SMS notification with mocked HTTP client
   12. Audible alarm with mocked audio backend
   13. Event clip creation & playability verification
   14. Event log persistence across restarts
   15. Live monitoring start/stop & Flask routes integration
   16. Model adapter preprocessing shapes (ConvLSTM, R3D-18, Two-Stream)
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
import torch

# Ensure backend/ imports resolve consistently alongside backend.* imports
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backend.app import create_app
from backend.config import Config
from backend.models.adapters import (
    ConvLSTMAdapter,
    DummyClassifierAdapter,
    ModelNotReadyError,
    R3D18Adapter,
    TwoStreamAdapter,
)
from backend.services import alert_service
from backend.services.camera_capture import (
    BufferFullError,
    CameraCapture,
    CapturedFrame,
    ThreadSafeFrameBuffer,
    normalize_camera_source,
)
from backend.services.clip_recorder import EventClipRecorder
from backend.services.incident_manager import AlertCooldownManager, ConfidenceValidator
from backend.services.live_pipeline import LivePipeline
from backend.services.notification_service import (
    AudibleAlarmNotifier,
    EmailNotifier,
    NotificationService,
    SMSNotifier,
)
from backend.services.sliding_window import SlidingWindowProcessor


class FakeVideoCapture:
    """In-memory mock for cv2.VideoCapture."""

    def __init__(
        self,
        source: Any,
        *,
        opened: bool = True,
        frames: Optional[List[Optional[np.ndarray]]] = None,
        fail_after: Optional[int] = None,
        fps: float = 15.0,
    ) -> None:
        self.source = source
        self._opened = opened
        self._frames = list(frames) if frames is not None else []
        self._fail_after = fail_after
        self._fps = fps
        self.read_calls = 0
        self.released = False
        self.props = {}

    def isOpened(self) -> bool:
        return self._opened and not self.released

    def set(self, prop: int, value: Any) -> bool:
        self.props[prop] = value
        return True

    def get(self, prop: int) -> float:
        if prop == cv2.CAP_PROP_FPS:
            return self._fps
        return 0.0

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self.isOpened():
            return False, None
        self.read_calls += 1
        if self._fail_after is not None and self.read_calls > self._fail_after:
            return False, None
        if self._frames:
            idx = (self.read_calls - 1) % len(self._frames)
            frm = self._frames[idx]
            if frm is None:
                return False, None
            return True, frm.copy()
        frame = np.full((64, 80, 3), (self.read_calls * 10) % 255, dtype=np.uint8)
        return True, frame

    def release(self) -> None:
        self.released = True


def _make_bgr_frames(count: int, height: int = 64, width: int = 80) -> List[np.ndarray]:
    frames: List[np.ndarray] = []
    for i in range(count):
        frame = np.full((height, width, 3), (i * 7) % 255, dtype=np.uint8)
        cv2.putText(frame, str(i + 1), (4, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        frames.append(frame)
    return frames


# ------------------------------------------------------------------ #
# 1 & 2. Camera Capture Initialization & Disconnection
# ------------------------------------------------------------------ #

def test_camera_capture_initialization_usb_and_rtsp():
    assert normalize_camera_source("0") == 0
    assert normalize_camera_source("2") == 2
    assert normalize_camera_source("rtsp://user:pass@192.168.1.10:554/stream") == "rtsp://user:pass@192.168.1.10:554/stream"

    opened_sources: List[Any] = []
    caps: List[FakeVideoCapture] = []

    def factory(src: Any) -> FakeVideoCapture:
        opened_sources.append(src)
        cap = FakeVideoCapture(src, opened=True)
        caps.append(cap)
        return cap

    cam = CameraCapture("0", buffer_size=8, target_fps=60.0, capture_factory=factory)
    assert cam.start() is True

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and cam.get_stats()["frames_captured"] < 3:
        time.sleep(0.01)

    stats = cam.get_stats()
    assert opened_sources == [0]
    assert stats["status"] == "connected"
    assert stats["frames_captured"] >= 3
    assert cam.get_latest_frame() is not None

    cam.stop(timeout=2.0)
    assert cam.status == "stopped"
    assert caps[0].released is True


def test_camera_disconnection_and_reconnection():
    attempt = 0

    def factory(src: Any) -> FakeVideoCapture:
        nonlocal attempt
        attempt += 1
        if attempt == 1:
            # Succeed for 2 frames then drop
            return FakeVideoCapture(src, opened=True, fail_after=2)
        if attempt == 2:
            # Simulate failed reconnect
            return FakeVideoCapture(src, opened=False)
        # Recover on 3rd attempt
        return FakeVideoCapture(src, opened=True)

    cam = CameraCapture(
        "rtsp://cam.local/live",
        buffer_size=16,
        target_fps=100.0,
        reconnect_delay=0.05,
        max_reconnect_attempts=5,
        capture_factory=factory,
    )
    cam.start()

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        stats = cam.get_stats()
        if stats["reconnect_count"] >= 2 and stats["frames_captured"] >= 4 and stats["status"] == "connected":
            break
        time.sleep(0.02)

    stats = cam.get_stats()
    cam.stop(timeout=2.0)

    assert attempt >= 3
    assert stats["reconnect_count"] >= 2
    assert stats["frames_captured"] >= 4

    # Also verify bounded max_reconnect_attempts stops cleanly in disconnected state
    fail_cam = CameraCapture(
        "rtsp://down.local/live",
        reconnect_delay=0.02,
        max_reconnect_attempts=2,
        capture_factory=lambda s: FakeVideoCapture(s, opened=False),
    )
    fail_cam.start()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and fail_cam.status != "disconnected":
        time.sleep(0.01)
    assert fail_cam.status == "disconnected"
    fail_cam.stop(timeout=1.0)


# ------------------------------------------------------------------ #
# 3. Frame Buffer Synchronization & Backpressure
# ------------------------------------------------------------------ #

def test_frame_buffer_synchronization_and_backpressure():
    buf = ThreadSafeFrameBuffer(maxsize=2)
    f1 = CapturedFrame(np.zeros((8, 8, 3), dtype=np.uint8), 1, 1.0, "0")
    f2 = CapturedFrame(np.zeros((8, 8, 3), dtype=np.uint8), 2, 2.0, "0")
    f3 = CapturedFrame(np.zeros((8, 8, 3), dtype=np.uint8), 3, 3.0, "0")

    assert buf.put(f1, timeout=0.5) is True
    assert buf.put(f2, timeout=0.5) is True

    # Buffer is full -> backpressure blocks and times out instead of dropping frames
    with pytest.raises(BufferFullError):
        buf.put(f3, timeout=0.05)

    # Multi-threaded producer unblocks as consumer drains
    consumed: List[int] = []

    def producer():
        assert buf.put(f3, timeout=1.0) is True

    prod = threading.Thread(target=producer)
    prod.start()
    time.sleep(0.03)
    consumed.append(buf.get(timeout=0.5).frame_index)  # type: ignore[union-attr]
    prod.join(timeout=1.0)
    consumed.append(buf.get(timeout=0.5).frame_index)  # type: ignore[union-attr]
    consumed.append(buf.get(timeout=0.5).frame_index)  # type: ignore[union-attr]

    assert consumed == [1, 2, 3]
    stats = buf.stats()
    assert stats["total_enqueued"] == 3
    assert stats["total_dequeued"] == 3
    assert stats["backpressure_waits"] >= 1


# ------------------------------------------------------------------ #
# 4 & 5. 16-Frame Sequence Creation & 8-Frame Sliding Window
# ------------------------------------------------------------------ #

def test_sliding_window_16_frame_sequences_and_8_frame_shift():
    window = SlidingWindowProcessor(sequence_length=16, window_shift=8)
    assert window.overlap == 8

    frames = _make_bgr_frames(32)
    clips = window.process_batch(frames)

    assert len(clips) == 3
    assert [(c.clip_index, c.start_frame, c.end_frame, len(c.frames)) for c in clips] == [
        (1, 1, 16, 16),
        (2, 9, 24, 16),
        (3, 17, 32, 16),
    ]
    # Remaining overlap frames in buffer after Clip 3 = 8 (frames 25..32)
    assert window.buffered_count == 8


# ------------------------------------------------------------------ #
# 6. Deterministic Dummy Classifier
# ------------------------------------------------------------------ #

def test_dummy_classifier_is_deterministic_and_supports_scenarios():
    frames = _make_bgr_frames(16)

    pos = DummyClassifierAdapter(scenario="positive_sequence")
    assert pos.is_dummy is True
    assert pos.is_trained is False
    r1 = pos.predict_clip(frames)
    r2 = pos.predict_clip(frames)
    assert r1["class"] == "Fight" and r1["confidence"] == 0.91
    assert r2["class"] == "Fight" and r2["confidence"] == 0.91

    neg = DummyClassifierAdapter(scenario="negative_sequence")
    r_neg = neg.predict_clip(frames)
    assert r_neg["class"] == "Normal Activity"
    assert r_neg["is_anomaly"] is False

    scripted = DummyClassifierAdapter(
        scenario="scripted",
        scripted_predictions=[("Fight", 0.91), ("Normal Activity", 0.45), ("Fight", 0.95)],
    )
    seq_results = [(scripted.predict_clip(frames)["class"], scripted.predict_clip(frames)["class"])]
    scripted.reset()
    assert [scripted.predict_clip(frames)["confidence"] for _ in range(3)] == [0.91, 0.45, 0.95]
    assert seq_results[0] == ("Fight", "Normal Activity")


# ------------------------------------------------------------------ #
# 7 & 8. Consecutive Threshold Validation & Counter Reset
# ------------------------------------------------------------------ #

def test_consecutive_threshold_validation_and_reset():
    validator = ConfidenceValidator(
        confidence_threshold=0.80,
        consecutive_clips_required=3,
        anomaly_classes=("Fight", "Fall", "Intrusion"),
    )

    # Positive confirmation: 0.85, 0.91, 0.87 -> triggers on 3rd
    o1 = validator.evaluate("Fight", 0.85)
    o2 = validator.evaluate("Fight", 0.91)
    o3 = validator.evaluate("Fight", 0.87)
    assert (o1.confirmed, o1.consecutive_count) == (False, 1)
    assert (o2.confirmed, o2.consecutive_count) == (False, 2)
    assert (o3.confirmed, o3.consecutive_count, o3.status) == (True, 3, "anomaly_confirmed")

    # Interrupted sequence: 0.91, 0.45, 0.95 -> resets on 0.45, does NOT confirm
    validator.reset()
    assert validator.evaluate("Fight", 0.91).consecutive_count == 1
    interrupted = validator.evaluate("Fight", 0.45)
    assert interrupted.confirmed is False
    assert interrupted.consecutive_count == 0
    after = validator.evaluate("Fight", 0.95)
    assert after.confirmed is False
    assert after.consecutive_count == 1

    # Non-anomalous class resets counter
    assert validator.evaluate("Normal Activity", 0.99).consecutive_count == 0
    # Monitoring stop reset
    validator.evaluate("Fight", 0.90)
    assert validator.consecutive_count == 1
    validator.reset()
    assert validator.consecutive_count == 0


# ------------------------------------------------------------------ #
# 9. Alert Cooldown (including Thread Safety)
# ------------------------------------------------------------------ #

def test_alert_cooldown_and_thread_safety():
    current_time = [1000.0]
    cooldown = AlertCooldownManager(cooldown_seconds=60.0, clock=lambda: current_time[0])

    # 10:00:00 -> allowed
    allowed, rem = cooldown.try_acquire("cam-1", "Fight")
    assert allowed is True and rem == 0.0

    # 10:00:10 & 10:00:30 -> blocked
    current_time[0] += 10.0
    allowed, rem = cooldown.try_acquire("cam-1", "Fight")
    assert allowed is False and rem == pytest.approx(50.0)

    current_time[0] += 20.0
    allowed, rem = cooldown.try_acquire("cam-1", "Fight")
    assert allowed is False and rem == pytest.approx(30.0)

    # Different camera or anomaly type is independent
    assert cooldown.try_acquire("cam-2", "Fight")[0] is True

    # 10:01:05 -> allowed after 60s elapsed
    current_time[0] += 35.0
    allowed, rem = cooldown.try_acquire("cam-1", "Fight")
    assert allowed is True and rem == 0.0

    # Thread-safety: 10 concurrent threads racing for same incident -> exactly 1 succeeds
    concurrent_cd = AlertCooldownManager(cooldown_seconds=60.0)
    results: List[bool] = []
    lock = threading.Lock()
    barrier = threading.Barrier(10)

    def worker():
        barrier.wait()
        ok, _ = concurrent_cd.try_acquire("cam-race", "Intrusion")
        with lock:
            results.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=2.0)

    assert results.count(True) == 1
    assert results.count(False) == 9


# ------------------------------------------------------------------ #
# 10, 11, 12. Notification Channels (Email, SMS, Audible Alarm)
# ------------------------------------------------------------------ #

def test_email_notification_with_mock_smtp():
    event = {
        "event_id": "evt_test_1",
        "timestamp": "2026-12-09T10:00:00+00:00",
        "camera_id": "cam-1",
        "anomaly_type": "Fight",
        "confidence": 0.92,
        "threshold": 0.80,
        "consecutive_clips": 3,
        "clip_path": "/tmp/evt_test_1.mp4",
    }

    with patch("smtplib.SMTP") as mock_smtp:
        server = mock_smtp.return_value.__enter__.return_value
        notifier = EmailNotifier(
            smtp_host="smtp.example.test",
            smtp_port=587,
            smtp_username="alerts@example.test",
            smtp_password="secret",
            use_tls=True,
            sender="alerts@example.test",
            recipients="sec1@example.test, sec2@example.test",
            test_mode=False,
        )
        res = notifier.send(event)
        assert res["status"] == "sent"
        mock_smtp.assert_called_once_with("smtp.example.test", 587, timeout=10)
        server.starttls.assert_called_once()
        server.login.assert_called_once_with("alerts@example.test", "secret")
        server.send_message.assert_called_once()


def test_sms_notification_with_mocked_http_client():
    event = {
        "event_id": "evt_test_2",
        "timestamp": "2026-12-09T10:00:00+00:00",
        "camera_id": "cam-1",
        "anomaly_type": "Intrusion",
        "confidence": 0.89,
    }

    # Unconfigured SMS logs and returns not_configured without crashing
    unconfigured = SMSNotifier(gateway_url="", api_key="", to_number="", test_mode=False)
    assert unconfigured.send(event)["status"] == "not_configured"

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    with patch("requests.post", return_value=mock_resp) as mock_post:
        sms = SMSNotifier(
            gateway_url="https://sms.example.test/send",
            api_key="test-key",
            from_number="+10000000000",
            to_number="+15555550199",
            test_mode=False,
        )
        res = sms.send(event)
        assert res["status"] == "sent"
        mock_post.assert_called_once()


def test_audible_alarm_and_channel_isolation():
    calls: List[Tuple[int, float]] = []
    started = threading.Event()
    release = threading.Event()

    def mock_backend(freq: int, dur: float, stop_evt: threading.Event) -> None:
        calls.append((freq, dur))
        started.set()
        release.wait(timeout=1.0)

    alarm = AudibleAlarmNotifier(
        enabled=True,
        frequency_hz=880,
        duration_seconds=0.5,
        test_mode=False,
        sound_backend=mock_backend,
        async_playback=True,
    )
    res1 = alarm.trigger({"event_id": "e1"})
    assert res1["status"] == "triggered"
    assert started.wait(timeout=1.0)
    # Second trigger while active does not overlap playback
    res2 = alarm.trigger({"event_id": "e2"})
    assert res2["status"] == "already_active"
    alarm.stop()
    release.set()
    assert len(calls) == 1

    # Unsupported audio environment fails gracefully
    broken_alarm = AudibleAlarmNotifier(
        enabled=True,
        test_mode=False,
        sound_backend=lambda f, d, e: (_ for _ in ()).throw(OSError("No audio device")),
        async_playback=False,
    )
    broken_res = broken_alarm.trigger({"event_id": "e3"})
    assert broken_res["status"] == "unavailable"

    # Independent channel isolation: SMTP failure must NOT block SMS or alarm
    failing_email = EmailNotifier(
        smtp_host="smtp.example.test",
        sender="a@example.test",
        recipients="b@example.test",
        test_mode=False,
        smtp_factory=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("SMTP down")),
    )
    mock_sms = SMSNotifier(
        gateway_url="https://sms.example.test",
        api_key="k",
        to_number="+1",
        test_mode=True,
    )
    mock_alarm = AudibleAlarmNotifier(enabled=True, test_mode=True)
    svc = NotificationService(email_notifier=failing_email, sms_notifier=mock_sms, alarm_notifier=mock_alarm)
    statuses = svc.notify({"event_id": "e4", "anomaly_type": "Fight", "confidence": 0.9})
    assert statuses["email"]["status"] == "failed"
    assert statuses["sms"]["status"] == "mocked"
    assert statuses["alarm"]["status"] == "mocked"


# ------------------------------------------------------------------ #
# 13 & 14. Event Clip Creation & Event Log Persistence
# ------------------------------------------------------------------ #

def test_event_clip_recording_playable(tmp_path):
    events_dir = tmp_path / "events"
    recorder = EventClipRecorder(
        events_dir=str(events_dir),
        fps=10.0,
        pre_event_seconds=0.5,   # 5 frames
        post_event_seconds=0.5,  # 5 frames
    )
    frames = _make_bgr_frames(30, height=64, width=80)
    for i in range(20):
        recorder.push_frame(frames[i], i + 1)

    completed_info: List[Tuple[str, str, int]] = []
    event_id, planned_path = recorder.start_recording(
        clip_frames=frames[4:20],
        clip_end_frame_index=20,
        on_complete=lambda eid, path, n: completed_info.append((eid, path, n)),
    )

    for i in range(20, 26):
        recorder.push_frame(frames[i], i + 1)

    assert recorder.wait_for_recording(event_id, timeout=5.0) is True
    status = recorder.get_recording_status(event_id)
    assert status is not None and status["completed"] is True
    saved_path = str(status["output_path"])
    assert os.path.isfile(saved_path)
    assert os.path.getsize(saved_path) > 0
    assert completed_info and completed_info[0][0] == event_id

    cap = cv2.VideoCapture(saved_path)
    assert cap.isOpened()
    read_count = 0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    while True:
        ok, _ = cap.read()
        if not ok:
            break
        read_count += 1
    cap.release()
    assert (width, height) == (80, 64)
    assert read_count >= 21  # 16 clip + 5 post (plus any pre-frames before clip)


def test_event_log_persistence_across_restarts(tmp_path, monkeypatch):
    results_dir = tmp_path / "results"
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(results_dir))

    created = alert_service.generate_alert(
        detection_id="live-24",
        detection_class="Fight",
        confidence=0.91,
        filename="live_source_0",
        event_id="evt_persist_1",
        camera_id="cam-lobby",
        source="0",
        threshold=0.80,
        consecutive_clips=3,
        alert_status="triggered",
        notification_status={"email": {"status": "mocked"}, "sms": {"status": "not_configured"}},
        clip_path="/tmp/events/evt_persist_1.mp4",
        clip_status="recording",
    )
    assert created["event_id"] == "evt_persist_1"
    alert_service.update_alert("evt_persist_1", {"clip_status": "saved"})

    # Simulate backend restart: read fresh from disk
    alerts_file = results_dir / "alerts.json"
    assert alerts_file.is_file()
    raw = json.loads(alerts_file.read_text(encoding="utf-8"))
    assert len(raw) == 1
    loaded = alert_service.get_alert("evt_persist_1")
    assert loaded is not None
    assert loaded["camera_id"] == "cam-lobby"
    assert loaded["anomaly_type"] == "Fight"
    assert loaded["threshold"] == 0.80
    assert loaded["consecutive_clips"] == 3
    assert loaded["clip_status"] == "saved"
    assert loaded["notification_status"]["email"]["status"] == "mocked"


# ------------------------------------------------------------------ #
# 15. Live Monitoring Start/Stop & Flask Integration
# ------------------------------------------------------------------ #

def test_live_pipeline_end_to_end_with_dummy_and_flask_routes(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "PRE_EVENT_SECONDS", 0.2)
    monkeypatch.setattr(Config, "POST_EVENT_SECONDS", 0.2)
    monkeypatch.setattr(Config, "EVENT_CLIP_FPS", 15.0)
    monkeypatch.setattr(Config, "TARGET_CAPTURE_FPS", 120.0)
    monkeypatch.setattr(Config, "NOTIFICATION_TEST_MODE", True)

    frames = _make_bgr_frames(40, height=64, width=80)
    dummy = DummyClassifierAdapter(scenario="positive_sequence")
    notif = NotificationService(
        email_notifier=EmailNotifier(
            smtp_host="smtp.example.test", sender="a@b.c", recipients="d@e.f", test_mode=True
        ),
        sms_notifier=SMSNotifier(
            gateway_url="https://sms.example.test", api_key="k", to_number="+1", test_mode=True
        ),
        alarm_notifier=AudibleAlarmNotifier(enabled=True, test_mode=True),
    )

    pipeline = LivePipeline(
        adapter=dummy,
        notification_service=notif,
        capture_factory=lambda s: FakeVideoCapture(s, opened=True, frames=frames),
    )

    assert pipeline.start(
        "0",
        camera_id="cam-test-0",
        confidence_threshold=0.80,
        consecutive_clips_required=3,
        sequence_length=16,
        window_shift=8,
        cooldown_seconds=60.0,
    ) is True

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        st = pipeline.get_status()
        if st["confirmed_anomaly"] and st["latest_alert"] is not None:
            break
        time.sleep(0.03)

    status = pipeline.get_status()
    assert status["active"] is True
    assert status["confirmed_anomaly"] is True
    assert status["clip_count"] >= 3
    assert status["latest_alert"] is not None
    assert status["latest_alert"]["camera_id"] == "cam-test-0"
    assert status["latest_alert"]["consecutive_clips"] == 3
    assert pipeline.get_annotated_jpeg() is not None

    assert pipeline.stop(timeout=3.0) is True
    assert pipeline.get_status()["active"] is False

    # Verify persistent alert stored and readable
    saved_alerts = alert_service.get_alerts()
    assert len(saved_alerts) == 1
    assert saved_alerts[0]["clip_status"] == "saved"
    assert os.path.isfile(saved_alerts[0]["clip_path"])

    # Verify Flask endpoints (/api/live/start, /status, /stop, /api/alerts/)
    app = create_app()
    client = app.test_client()

    with patch(
        "backend.services.camera_capture.cv2.VideoCapture",
        side_effect=lambda s: FakeVideoCapture(s, opened=True, frames=frames),
    ):
        resp_start = client.post("/api/live/start", json={"source": "0", "model_mode": "dummy"})
        assert resp_start.status_code == 200
        assert resp_start.get_json()["status"] == "active"

        resp_status = client.get("/api/live/status")
        assert resp_status.status_code == 200
        assert resp_status.get_json()["active"] is True

        resp_stop = client.post("/api/live/stop")
        assert resp_stop.status_code == 200
        assert resp_stop.get_json()["status"] == "inactive"

    resp_alerts = client.get("/api/alerts/")
    assert resp_alerts.status_code == 200
    assert resp_alerts.get_json()["total"] == 1


def test_live_low_confidence_anomaly_is_reported_as_uncertain(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "TARGET_CAPTURE_FPS", 120.0)
    monkeypatch.setattr(Config, "NOTIFICATION_TEST_MODE", True)

    frames = _make_bgr_frames(40, height=64, width=80)
    pipeline = LivePipeline(
        adapter=DummyClassifierAdapter(scenario="low_confidence_anomaly"),
        capture_factory=lambda s: FakeVideoCapture(s, opened=True, frames=frames),
    )
    assert pipeline.start("0", sequence_length=16, window_shift=8) is True
    try:
        deadline = time.monotonic() + 5.0
        result = None
        while time.monotonic() < deadline:
            result = pipeline.get_status()["latest_result"]
            if result:
                break
            time.sleep(0.03)

        assert result is not None
        assert result["class"] == "Uncertain"
        assert result["raw_class"] == "Fight"
        assert result["confidence"] < result["threshold"]
        assert result["confirmed_anomaly"] is False
    finally:
        pipeline.stop(timeout=3.0)


# ------------------------------------------------------------------ #
# 16. Model Adapters Compatibility
# ------------------------------------------------------------------ #

def test_model_adapters_shapes_and_unloaded_handling(tmp_path):
    frames = _make_bgr_frames(16, height=120, width=160)

    conv = ConvLSTMAdapter(model_path=str(tmp_path / "missing.h5"))
    assert conv.is_trained is False
    arr = conv.preprocess(frames)
    assert arr.shape == (1, 16, 64, 64, 3)
    assert arr.dtype == np.float32
    with pytest.raises(ModelNotReadyError):
        conv.predict_clip(frames)

    r3d = R3D18Adapter(checkpoint_path=str(tmp_path / "missing.pt"), device="cpu")
    assert r3d.is_trained is False
    r3d_tensor = r3d.preprocess(frames)
    assert isinstance(r3d_tensor, torch.Tensor)
    assert tuple(r3d_tensor.shape) == (1, 3, 16, 112, 112)
    assert r3d_tensor.dtype == torch.float32
    with pytest.raises(ModelNotReadyError):
        r3d.predict_clip(frames)

    two_stream = TwoStreamAdapter(models_dir=str(tmp_path), device="cpu")
    assert two_stream.is_trained is False
    rgb_t, flow_t = two_stream.preprocess(frames)
    assert tuple(rgb_t.shape) == (3, 3, 112, 112)
    assert tuple(flow_t.shape) == (3, 10, 112, 112)
    with pytest.raises(ModelNotReadyError):
        two_stream.predict_clip(frames)


def test_r3d18_and_two_stream_adapters_inference_with_checkpoints(tmp_path):
    from backend.models.r3d_model import ARCHITECTURE, CLASS_TO_IDX, ModelConfig, build_model
    from backend.r3d_checkpoint import FORMAT_VERSION, write_checkpoint
    from backend.r3d_data import SMOKE_SOURCE, preprocessing_metadata

    frames = _make_bgr_frames(16, height=120, width=160)

    # 1. R3D-18 real checkpoint round-trip & forward pass
    r3d_model = build_model(ModelConfig(pretrained=False, dropout=0.3, hidden_features=0), load_pretrained=False)
    r3d_ckpt = tmp_path / "r3d_smoke.pt"
    write_checkpoint(
        r3d_ckpt,
        {
            "format_version": FORMAT_VERSION,
            "architecture": ARCHITECTURE,
            "class_to_idx": CLASS_TO_IDX,
            "preprocessing": preprocessing_metadata(),
            "source": SMOKE_SOURCE,
            "epoch": 1,
            "checkpoint_id": "test-r3d-ckpt",
            "model_config": {"pretrained": False, "dropout": 0.3, "hidden_features": 0},
            "model_state": r3d_model.state_dict(),
        },
    )
    r3d = R3D18Adapter(checkpoint_path=str(r3d_ckpt), device="cpu")
    assert r3d.is_trained is True
    r3d_pred = r3d.predict_clip(frames)
    assert r3d_pred["class"] in ("NonFight", "Fight")
    assert sum(r3d_pred["all_probabilities"].values()) == pytest.approx(1.0, abs=1e-3)

    # 2. Two-Stream real checkpoint round-trip & RGB+Farneback flow fusion
    ts_dir = tmp_path / "two_stream"
    ts_dir.mkdir()
    rgb_net = TwoStreamAdapter._build_resnet18(input_channels=3, num_classes=2)
    flow_net = TwoStreamAdapter._build_resnet18(input_channels=10, num_classes=2)
    torch.save(rgb_net.state_dict(), ts_dir / "rgb_model.pth")
    torch.save(flow_net.state_dict(), ts_dir / "flow_model.pth")
    torch.save(
        {
            "classes": ["NonFight", "Fight"],
            "image_size": 112,
            "flow_channels": 10,
            "fusion_weights": [0.5, 0.5],
        },
        ts_dir / "model_config.pth",
    )
    two_stream = TwoStreamAdapter(models_dir=str(ts_dir), device="cpu")
    assert two_stream.is_trained is True
    ts_pred = two_stream.predict_clip(frames)
    assert ts_pred["class"] in ("NonFight", "Fight")
    assert sum(ts_pred["all_probabilities"].values()) == pytest.approx(1.0, abs=1e-3)
    assert set(ts_pred["stream_probabilities"]) == {"rgb", "flow"}
    assert ts_pred["fusion_weights"] == pytest.approx(
        [0.5, 0.5]
    )


def test_flask_live_validation_alarm_snapshot_and_clip_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "RESULTS_FOLDER", str(tmp_path / "results"))
    monkeypatch.setattr(Config, "EVENTS_FOLDER", str(tmp_path / "events"))
    monkeypatch.setattr(Config, "R3D_CHECKPOINT_PATH", str(tmp_path / "missing.pt"))

    app = create_app()
    client = app.test_client()

    # Ensure monitor starts inactive
    client.post("/api/live/stop")

    try:
        sys_status = client.get("/api/system/status")
        assert sys_status.status_code == 200
        assert sys_status.get_json()["live_ready"] is True

        # Invalid inputs rejected with 400 (without touching real camera hardware)
        assert client.post("/api/live/start", json={"source": ""}).status_code == 400
        assert client.post("/api/live/start", json={"source": "0", "model_mode": "unknown"}).status_code == 400
        assert client.post("/api/live/start", json={"source": "0", "model_mode": "r3d18"}).status_code == 400
        assert client.get("/api/live/snapshot").status_code == 404

        frames = _make_bgr_frames(20, height=64, width=80)
        with patch(
            "backend.services.camera_capture.cv2.VideoCapture",
            side_effect=lambda s: FakeVideoCapture(s, opened=True, frames=frames),
        ):
            assert client.post("/api/live/start", json={"source": "0", "model_mode": "dummy"}).status_code == 200
            # Duplicate start returns 409
            assert client.post("/api/live/start", json={"source": "0"}).status_code == 409

            # Wait briefly for a captured frame so snapshot returns JPEG
            deadline = time.monotonic() + 2.0
            snap_status = 404
            while time.monotonic() < deadline:
                resp_snap = client.get("/api/live/snapshot")
                snap_status = resp_snap.status_code
                if snap_status == 200:
                    assert resp_snap.mimetype == "image/jpeg"
                    break
                time.sleep(0.02)
            assert snap_status == 200

            alarm_resp = client.post("/api/live/alarm/stop")
            assert alarm_resp.status_code == 200
            assert alarm_resp.get_json()["alarm_active"] is False

            assert client.post("/api/live/stop").status_code == 200
    finally:
        client.post("/api/live/stop")

    # Alert clip serving endpoint
    clip_file = tmp_path / "events" / "sample.mp4"
    clip_file.parent.mkdir(parents=True, exist_ok=True)
    clip_file.write_bytes(b"fake-video-bytes")
    alert_service.generate_alert(
        detection_id="live-16",
        detection_class="Fight",
        confidence=0.92,
        filename="live_source_0",
        event_id="evt_clip_route",
        clip_path=str(clip_file),
    )
    assert client.get("/api/alerts/evt_clip_route/clip").status_code == 200
    assert client.get("/api/alerts/nonexistent/clip").status_code == 404


def test_email_unconfigured_and_test_mode_notifications():
    event = {"event_id": "evt_1", "camera_id": "cam-0", "anomaly_type": "Fight", "confidence": 0.9}
    unconfigured = EmailNotifier(smtp_host="", sender="", recipients="", test_mode=False)
    assert unconfigured.send(event)["status"] == "not_configured"

    mocked = EmailNotifier(
        smtp_host="smtp.example.test",
        sender="alerts@example.test",
        recipients="sec@example.test",
        test_mode=True,
    )
    res = mocked.send(event)
    assert res["status"] == "mocked"
    assert len(mocked.sent_messages) == 1

def test_continuous_alarm_repeats_until_stopped():
    calls = []

    def backend(freq: int, dur: float, stop_evt: threading.Event) -> None:
        calls.append(dur)
        if len(calls) >= 3:
            stop_evt.set()

    alarm = AudibleAlarmNotifier(
        enabled=True,
        duration_seconds=1.5,
        continuous=True,
        test_mode=False,
        sound_backend=backend,
        async_playback=False,
    )
    result = alarm.trigger({"event_id": "loop"})
    assert result["status"] == "triggered"
    assert len(calls) == 3
    assert all(duration <= 0.35 for duration in calls)
