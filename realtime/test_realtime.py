"""
Automated test suite for Group 15 / Abhishek's real-time violence detection module.

Covers all 12 Phase-10 checks and Scenarios A-F:
- TEST A: Three consecutive high-confidence clips -> One alert
- TEST B: High confidence followed by low confidence -> Counter resets
- TEST C: Continuous high confidence -> Cooldown suppresses repeated notifications
- TEST D: Camera disconnected -> Graceful error handling and reconnection recovery
- TEST E: Email credentials missing -> Pipeline & logging continue without crashing
- TEST F: Dummy classifier enabled -> End-to-end real-time pipeline & demo video
"""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import torch
import torch.nn as nn

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from realtime.alert_manager import AlertManager
from realtime.camera import CameraStatus, VideoCameraStream
from realtime.config import RealtimeConfig, load_config
from realtime.event_logger import EventLogEntry, EventLogger
from realtime.event_recorder import EventRecorder
from realtime.frame_buffer import SlidingWindowBuffer
from realtime.inference import (
    DummyClassifier,
    ThreeDCNNInference,
    TwoStreamInference,
    _outputs_to_probs,
    prepare_flow_tensor,
    prepare_rgb_tensor,
)
from realtime.realtime_main import run_pipeline


class _Logits3DCNN(nn.Module):
    def forward(self, rgb: torch.Tensor) -> torch.Tensor:
        assert rgb.shape == (1, 3, 16, 112, 112)
        return torch.tensor([[0.1, 2.4]], dtype=torch.float32, device=rgb.device)


class _ProbsTwoStream(nn.Module):
    """Returns already-normalized probabilities to test no double-softmax."""

    def forward(self, rgb: torch.Tensor, flow: torch.Tensor) -> torch.Tensor:
        assert rgb.shape == (1, 3, 16, 112, 112)
        assert flow.shape == (1, 2, 16, 112, 112)
        return torch.tensor([[0.12, 0.88]], dtype=torch.float32, device=rgb.device)


class _FlakyCapture:
    """Simulates a live camera that disconnects after 2 frames and reconnects cleanly."""

    attempts = 0

    def __init__(self, _source) -> None:
        type(self).attempts += 1
        self._attempt_id = type(self).attempts
        self._reads = 0
        self._opened = self._attempt_id != 2  # 2nd attempt fails to open, 3rd succeeds

    def isOpened(self) -> bool:
        return self._opened

    def get(self, prop_id: int) -> float:
        if prop_id == cv2.CAP_PROP_FPS:
            return 25.0
        if prop_id == cv2.CAP_PROP_FRAME_WIDTH:
            return 160.0
        if prop_id == cv2.CAP_PROP_FRAME_HEIGHT:
            return 120.0
        return 0.0

    def read(self):
        self._reads += 1
        if self._attempt_id == 1 and self._reads > 2:
            # Simulate stream drop
            return False, None
        frame = np.full((120, 160, 3), 40, dtype=np.uint8)
        return True, frame

    def release(self) -> None:
        self._opened = False


def build_demo_source_video(out_path: Path) -> Path:
    """Create a deterministic normal -> fight -> normal video for end-to-end testing."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    normal_sample = PROJECT_ROOT / "backend" / "samples" / "sample_normal_patrol.mp4"
    fight_sample = PROJECT_ROOT / "backend" / "samples" / "sample_violence_incident.mp4"

    width, height, fps = 320, 240, 25.0
    writer = cv2.VideoWriter(
        str(out_path), cv2.VideoWriter_fourcc(*"XVID"), fps, (width, height)
    )
    if not writer.isOpened():
        writer = cv2.VideoWriter(
            str(out_path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (width, height)
        )
    assert writer.isOpened(), f"Failed to open VideoWriter for {out_path}"

    def append_clip(src: Path, repeats: int) -> None:
        for _ in range(repeats):
            cap = cv2.VideoCapture(str(src))
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height))
                writer.write(frame)
            cap.release()

    try:
        if normal_sample.exists() and fight_sample.exists():
            append_clip(normal_sample, 1)  # ~75 frames normal
            append_clip(fight_sample, 2)   # ~150 frames fight
            append_clip(normal_sample, 1)  # ~75 frames normal
        else:
            for i in range(200):
                frame = np.zeros((height, width, 3), dtype=np.uint8)
                if 60 <= i < 140:
                    cx = int(width / 2 + np.sin(i * 1.9) * 55)
                    cy = int(height / 2 + np.cos(i * 2.1) * 40)
                    cv2.circle(frame, (cx, cy), 28, (0, 0, 255), -1)
                else:
                    cx = int(20 + (i % 60) * 4)
                    cv2.circle(frame, (cx, height // 2), 14, (80, 200, 80), -1)
                writer.write(frame)
    finally:
        writer.release()

    return out_path


class RealtimeSuiteTests(unittest.TestCase):
    def test_01_02_03_sliding_window_ordering_and_stride(self) -> None:
        buf = SlidingWindowBuffer(window_size=16, stride=8, pre_event_maxlen=32)
        emitted_first_indices = []
        for idx in range(40):
            frame = np.full((32, 32, 3), idx, dtype=np.uint8)
            clip = buf.push(frame)
            if clip is not None:
                self.assertEqual(len(clip), 16)
                # Verify strict chronological ordering
                vals = [int(f[0, 0, 0]) for f in clip]
                self.assertEqual(vals, list(range(vals[0], vals[0] + 16)))
                emitted_first_indices.append(vals[0])

        # Emits at frame 16 (start=0), frame 24 (start=8), frame 32 (start=16), frame 40 (start=24)
        self.assertEqual(emitted_first_indices, [0, 8, 16, 24])

    def test_04_tensor_dimensions_and_05_model_adapters(self) -> None:
        frames = [
            np.random.randint(0, 255, (140, 180, 3), dtype=np.uint8) for _ in range(16)
        ]
        rgb = prepare_rgb_tensor(frames)
        flow = prepare_flow_tensor(frames)
        self.assertEqual(tuple(rgb.shape), (1, 3, 16, 112, 112))
        self.assertEqual(tuple(flow.shape), (1, 2, 16, 112, 112))

        # Logits vs probabilities double-softmax guard
        p_from_probs = _outputs_to_probs(np.array([0.12, 0.88]))
        self.assertAlmostEqual(p_from_probs[0], 0.12, places=4)
        self.assertAlmostEqual(p_from_probs[1], 0.88, places=4)

        p_from_logits = _outputs_to_probs(np.array([0.0, 2.0]))
        self.assertAlmostEqual(p_from_logits[0] + p_from_logits[1], 1.0, places=5)
        self.assertGreater(p_from_logits[1], 0.85)

        dummy = DummyClassifier()
        static_frames = [np.zeros((64, 64, 3), dtype=np.uint8) for _ in range(16)]
        d_pred = dummy.predict(static_frames)
        self.assertTrue(d_pred.is_dummy)
        self.assertEqual(d_pred.predicted_class, "NonFight")
        self.assertEqual(d_pred.class_index, 0)

        cnn = ThreeDCNNInference(_Logits3DCNN(), device="cpu")
        cnn_pred = cnn.predict(frames)
        self.assertFalse(cnn_pred.is_dummy)
        self.assertEqual(cnn_pred.predicted_class, "Fight")
        self.assertEqual(cnn_pred.class_index, 1)
        self.assertGreater(cnn_pred.fight_confidence, 0.85)

        ts = TwoStreamInference(_ProbsTwoStream(), device="cpu")
        ts_pred = ts.predict(frames)
        self.assertAlmostEqual(ts_pred.fight_confidence, 0.88, places=4)
        self.assertAlmostEqual(ts_pred.nonfight_confidence, 0.12, places=4)

    def test_scenario_a_three_consecutive_high_confidence_triggers_one_alert(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cfg = RealtimeConfig(
                confidence_threshold=0.80,
                consecutive_clips_required=3,
                alert_cooldown_seconds=60.0,
                events_dir=tmp / "events",
                event_log_csv=tmp / "event_logs.csv",
                sound_enabled=False,
                async_alert_dispatch=False,
            )
            mgr = AlertManager(config=cfg)
            frames = [np.zeros((64, 64, 3), dtype=np.uint8) for _ in range(16)]

            outcomes = []
            for conf in (0.91, 0.87, 0.94):
                dec, out = mgr.process_prediction(
                    conf, "Fight", "Dummy", frames_bgr=frames, is_dummy_model=True
                )
                if out is not None:
                    outcomes.append(out)

            self.assertEqual(len(outcomes), 1)
            self.assertTrue(Path(outcomes[0].clip_path).exists())
            self.assertTrue((tmp / "event_logs.csv").exists())

    def test_scenario_b_low_confidence_resets_counter(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cfg = RealtimeConfig(
                confidence_threshold=0.80,
                consecutive_clips_required=3,
                alert_cooldown_seconds=60.0,
                events_dir=tmp / "events",
                event_log_csv=tmp / "event_logs.csv",
                sound_enabled=False,
                async_alert_dispatch=False,
            )
            mgr = AlertManager(config=cfg)

            d1 = mgr.evaluate_confidence(0.92)
            self.assertEqual((d1.consecutive_count, d1.should_trigger), (1, False))

            d2 = mgr.evaluate_confidence(0.45)
            self.assertEqual((d2.consecutive_count, d2.should_trigger), (0, False))

            d3 = mgr.evaluate_confidence(0.91)
            self.assertEqual((d3.consecutive_count, d3.should_trigger), (1, False))

    def test_scenario_c_60s_cooldown_suppresses_repeated_notifications(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            now = [5000.0]
            cfg = RealtimeConfig(
                confidence_threshold=0.80,
                consecutive_clips_required=3,
                alert_cooldown_seconds=60.0,
                events_dir=tmp / "events",
                event_log_csv=tmp / "event_logs.csv",
                email_enabled=True,
                sms_enabled=True,
                sound_enabled=False,
                async_alert_dispatch=False,
                smtp_host="smtp.example.local",
                smtp_port=587,
                smtp_user="u",
                smtp_password="p",
                alert_email_from="from@example.local",
                alert_email_to="to@example.local",
                sms_gateway_url="https://sms.example.local/api",
                sms_api_key="key",
                sms_from="+100",
                sms_to="+199",
            )
            mgr = AlertManager(config=cfg, clock=lambda: now[0])
            frames = [np.zeros((64, 64, 3), dtype=np.uint8) for _ in range(16)]

            smtp_cm = MagicMock()
            smtp_cm.__enter__.return_value = MagicMock()
            http_cm = MagicMock()
            http_resp = MagicMock()
            http_resp.status = 200
            http_cm.__enter__.return_value = http_resp

            with patch("realtime.alert_manager.smtplib.SMTP", return_value=smtp_cm) as smtp_cls, \
                 patch("realtime.alert_manager.urllib.request.urlopen", return_value=http_cm) as url_fn:
                triggered = []
                # 30 consecutive high-confidence clips over 58 seconds -> ONLY 1 alert!
                for i in range(30):
                    now[0] = 5000.0 + i * 1.9
                    _, out = mgr.process_prediction(
                        0.93, "Fight", "3DCNN", frames_bgr=frames, is_dummy_model=False
                    )
                    if out is not None:
                        triggered.append(out)

                self.assertEqual(len(triggered), 1)
                self.assertEqual(smtp_cls.call_count, 1)
                self.assertEqual(url_fn.call_count, 1)

                # Past 60s cooldown (1st alert fired at 5003.8) -> requires 3 consecutive positive clips for next incident
                for offset in (65.0, 66.0):
                    now[0] = 5000.0 + offset
                    _, out = mgr.process_prediction(
                        0.90, "Fight", "3DCNN", frames_bgr=frames, is_dummy_model=False
                    )
                    self.assertIsNone(out)

                now[0] = 5067.0
                _, out2 = mgr.process_prediction(
                    0.92, "Fight", "3DCNN", frames_bgr=frames, is_dummy_model=False
                )
                self.assertIsNotNone(out2)
                self.assertEqual(smtp_cls.call_count, 2)
                self.assertEqual(url_fn.call_count, 2)

            # Verify CSV log appended both rows without overwriting
            with open(tmp / "event_logs.csv", "r", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2)
            self.assertEqual(list(rows[0].keys()), EventLogger.FIELDNAMES)

    def test_scenario_d_camera_disconnect_and_reconnect_and_shutdown(self) -> None:
        _FlakyCapture.attempts = 0
        cam = VideoCameraStream(
            source="rtsp://flaky.local/stream",
            capture_factory=_FlakyCapture,
            reconnect_delay_seconds=0.05,
            max_reconnect_attempts=5,
        ).start()

        frames_received = []
        try:
            for _ in range(5):
                ok, frame = cam.read(timeout=2.0)
                if ok and frame is not None:
                    frames_received.append(frame)
        finally:
            cam.stop()

        self.assertGreaterEqual(len(frames_received), 4)
        self.assertGreaterEqual(cam.reconnect_count, 1)
        self.assertEqual(cam.status, CameraStatus.DISCONNECTED)

    def test_scenario_e_missing_email_credentials_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cfg = RealtimeConfig(
                confidence_threshold=0.80,
                consecutive_clips_required=2,
                alert_cooldown_seconds=60.0,
                events_dir=tmp / "events",
                event_log_csv=tmp / "event_logs.csv",
                email_enabled=True,
                sms_enabled=True,
                sound_enabled=False,
                async_alert_dispatch=False,
                smtp_host="",  # Missing!
                alert_email_to="",
                sms_gateway_url="",
            )
            mgr = AlertManager(config=cfg)
            frames = [np.zeros((64, 64, 3), dtype=np.uint8) for _ in range(16)]

            mgr.process_prediction(0.9, "Fight", "Dummy", frames_bgr=frames, is_dummy_model=False)
            _, outcome = mgr.process_prediction(
                0.9, "Fight", "Dummy", frames_bgr=frames, is_dummy_model=False
            )
            self.assertIsNotNone(outcome)
            self.assertEqual(outcome.email_status, "missing_credentials")
            self.assertEqual(outcome.sms_status, "missing_credentials")
            self.assertTrue(Path(outcome.clip_path).exists())
            self.assertTrue((tmp / "event_logs.csv").exists())

    def test_scenario_f_end_to_end_dummy_pipeline_and_demo_recording(self) -> None:
        results_dir = PROJECT_ROOT / "results"
        events_dir = results_dir / "events"
        csv_log = results_dir / "event_logs.csv"
        demo_input = results_dir / "demo_input.avi"
        demo_output = results_dir / "demo_realtime.avi"

        for p in (csv_log, demo_output):
            if p.exists():
                p.unlink()
        if events_dir.exists():
            for clip in events_dir.glob("*.avi"):
                clip.unlink()

        build_demo_source_video(demo_input)

        cfg = RealtimeConfig(
            camera_source=str(demo_input),
            camera_id="CAM-DEMO-01",
            frame_count=16,
            frame_stride=8,
            confidence_threshold=0.80,
            consecutive_clips_required=3,
            alert_cooldown_seconds=60.0,
            selected_model="dummy",
            dummy_motion_threshold=0.007,
            dummy_sensitivity=450.0,
            events_dir=events_dir,
            event_log_csv=csv_log,
            email_enabled=False,
            sms_enabled=False,
            sound_enabled=False,
            async_alert_dispatch=False,
        )

        summary = run_pipeline(
            config=cfg,
            headless=True,
            save_demo_path=demo_output,
        )

        self.assertGreaterEqual(summary["total_frames"], 200)
        self.assertGreaterEqual(summary["total_clips"], 15)
        self.assertEqual(summary["alerts_triggered"], 1)

        self.assertTrue(demo_output.exists())
        self.assertGreater(demo_output.stat().st_size, 10_000)
        self.assertTrue(csv_log.exists())

        with open(csv_log, "r", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event_type"], "Fight")
        self.assertEqual(rows[0]["camera_id"], "CAM-DEMO-01")
        self.assertEqual(rows[0]["model_name"], "DummyClassifier (TEST ONLY)")
        self.assertGreater(float(rows[0]["confidence"]), 0.80)

        saved_clip = Path(rows[0]["clip_path"])
        self.assertTrue(saved_clip.exists())
        self.assertTrue(saved_clip.name.startswith("event_") and saved_clip.suffix == ".avi")
        cap = cv2.VideoCapture(str(saved_clip))
        self.assertTrue(cap.isOpened())
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        self.assertGreaterEqual(frame_count, 16)

    def test_scenario_e_multicamera_independent_cooldowns_and_audible_alarm(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            now = [100.0]
            cfg = RealtimeConfig(
                confidence_threshold=0.80,
                consecutive_clips_required=3,
                alert_cooldown_seconds=60.0,
                events_dir=tmp / "events",
                event_log_csv=tmp / "event_logs.csv",
                email_enabled=False,
                sms_enabled=False,
                sound_enabled=True,
                alarm_duration_seconds=0.5,
                async_alert_dispatch=False,
            )
            mgr = AlertManager(config=cfg, clock=lambda: now[0])
            frames = [np.zeros((64, 64, 3), dtype=np.uint8) for _ in range(16)]

            with patch("winsound.Beep") as beep_mock:
                # CAM-01 triggers 1 alert
                for _ in range(3):
                    _, out1 = mgr.process_prediction(
                        0.91, "Fight", "Dummy", frames_bgr=frames, is_dummy_model=True, camera_id="CAM-01"
                    )
                self.assertIsNotNone(out1)
                self.assertTrue(out1.sound_played)
                calls_after_first = beep_mock.call_count
                self.assertGreaterEqual(calls_after_first, 1)

                # CAM-01 in cooldown -> alarm must NOT repeat
                for _ in range(3):
                    now[0] += 2.0
                    _, sup = mgr.process_prediction(
                        0.95, "Fight", "Dummy", frames_bgr=frames, is_dummy_model=True, camera_id="CAM-01"
                    )
                    self.assertIsNone(sup)
                self.assertEqual(beep_mock.call_count, calls_after_first)

                # CAM-02 is a separate camera -> triggers independently without being blocked by CAM-01
                for _ in range(3):
                    _, out2 = mgr.process_prediction(
                        0.92, "Fight", "Dummy", frames_bgr=frames, is_dummy_model=True, camera_id="CAM-02"
                    )
                self.assertIsNotNone(out2)
                self.assertEqual(out2.camera_id, "CAM-02")
                self.assertGreater(beep_mock.call_count, calls_after_first)

            # Audio hardware failure must not crash the app
            with patch("winsound.Beep", side_effect=RuntimeError("No audio device")), \
                 patch("builtins.print", side_effect=OSError("No stdout")):
                self.assertFalse(mgr.play_audible_alarm())

    def test_load_config_reads_smtp_username_env(self) -> None:
        with patch.dict("os.environ", {"SMTP_USERNAME": "sentinel@example.org"}, clear=False):
            cfg = load_config(env_file=Path("nonexistent.env"))
            self.assertEqual(cfg.smtp_user, "sentinel@example.org")


if __name__ == "__main__":
    unittest.main(verbosity=2)
