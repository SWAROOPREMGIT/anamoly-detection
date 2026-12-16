"""
Real-time anomaly detection pipeline coordinator.

Architecture:
    Camera / RTSP
        -> Dedicated Capture Thread (CameraCapture)
        -> Thread-Safe Frame Buffer (ThreadSafeFrameBuffer with backpressure)
        -> Sliding Window Processor (16 frames, shift 8, overlap 8)
        -> Model Adapter Inference (Dummy / ConvLSTM / R3D-18 / Two-Stream)
        -> Confidence Validator (threshold + consecutive clips required)
        -> Alert Cooldown Manager (per camera_id + anomaly_type)
        -> Event Clip Recorder + Persistent Event Log + Multi-channel Notifications
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from ..models import two_stream_model
    from ..models.adapters import BaseModelAdapter, ModelNotReadyError, create_model_adapter
    from ..models.model_utils import is_model_loaded
    from .alert_service import generate_alert, update_alert
    from .camera_capture import CameraCapture, ThreadSafeFrameBuffer
    from .clip_recorder import EventClipRecorder, generate_event_id
    from .incident_manager import AlertCooldownManager, ConfidenceValidator
    from .notification_service import NotificationService
    from .sliding_window import SlidingWindowClip, SlidingWindowProcessor
else:
    from config import Config
    import models.two_stream_model as two_stream_model
    from models.adapters import BaseModelAdapter, ModelNotReadyError, create_model_adapter
    from models.model_utils import is_model_loaded
    from services.alert_service import generate_alert, update_alert
    from services.camera_capture import CameraCapture, ThreadSafeFrameBuffer
    from services.clip_recorder import EventClipRecorder, generate_event_id
    from services.incident_manager import AlertCooldownManager, ConfidenceValidator
    from services.notification_service import NotificationService
    from services.sliding_window import SlidingWindowClip, SlidingWindowProcessor

logger = logging.getLogger(__name__)


def _default_live_mode() -> str:
    """Prefer an already-loaded trained model over the configured fallback."""
    if two_stream_model.RGB_MODEL is not None and two_stream_model.FLOW_MODEL is not None:
        return "two_stream"
    if is_model_loaded():
        return "convlstm"
    return Config.MODEL_MODE


class LivePipeline:
    """
    Coordinates dedicated camera capture, sliding-window inference,
    consecutive confidence validation, cooldown, clip recording,
    notifications, and SSE/MJPEG streaming state.
    """

    def __init__(
        self,
        *,
        adapter: Optional[BaseModelAdapter] = None,
        notification_service: Optional[NotificationService] = None,
        cooldown_manager: Optional[AlertCooldownManager] = None,
        capture_factory: Optional[Callable[[Any], Any]] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None

        self.active: bool = False
        self.source: Optional[str] = None
        self.camera_id: Optional[str] = None
        self.started_at: Optional[str] = None
        self.frame_count: int = 0
        self.clip_count: int = 0

        self._adapter: Optional[BaseModelAdapter] = adapter
        # True only when the adapter was picked by this pipeline, not injected by a caller.
        self._adapter_auto: bool = False
        self._capture_factory = capture_factory
        self._capture: Optional[CameraCapture] = None
        self._buffer: Optional[ThreadSafeFrameBuffer] = None
        self._window: Optional[SlidingWindowProcessor] = None
        self._validator: Optional[ConfidenceValidator] = None
        self._cooldown = cooldown_manager or AlertCooldownManager(
            cooldown_seconds=Config.ALERT_COOLDOWN_SECONDS
        )
        self._notifications = notification_service or NotificationService()
        # Keep beeping while the incident stays confirmed.
        self._notifications.alarm.continuous = True
        self._recorder: Optional[EventClipRecorder] = None

        self.latest_result: Optional[Dict[str, Any]] = None
        self._results_buffer: List[Dict[str, Any]] = []
        self._latest_alert: Optional[Dict[str, Any]] = None
        self._alert_status: str = "idle"  # idle | triggered | cooldown_active
        self._detection_status: str = "idle"  # idle | monitoring | normal | pending_confirmation | anomaly_confirmed
        self._confirmed_anomaly: bool = False
        self._last_error: Optional[str] = None

    def start(
        self,
        source: Any,
        *,
        camera_id: Optional[str] = None,
        model_mode: Optional[str] = None,
        dummy_scenario: Optional[str] = None,
        adapter: Optional[BaseModelAdapter] = None,
        confidence_threshold: Optional[float] = None,
        consecutive_clips_required: Optional[int] = None,
        sequence_length: Optional[int] = None,
        window_shift: Optional[int] = None,
        cooldown_seconds: Optional[float] = None,
        capture_factory: Optional[Callable[[Any], Any]] = None,
    ) -> bool:
        with self._lock:
            if self.active:
                return False

            if adapter is not None:
                chosen_adapter = adapter
            elif model_mode is not None or dummy_scenario is not None:
                chosen_adapter = create_model_adapter(
                    mode=model_mode,
                    dummy_scenario=dummy_scenario,
                )
            elif (
                self._adapter is None
                or (
                    self._adapter_auto
                    and self._adapter.mode == "dummy"
                    and _default_live_mode() != "dummy"
                )
            ):
                # A stale auto-picked dummy must not shadow the loaded Two-Stream model.
                chosen_adapter = create_model_adapter(mode=_default_live_mode())
                self._adapter_auto = True
            else:
                chosen_adapter = self._adapter
            if not chosen_adapter.is_dummy and not chosen_adapter.is_trained:
                raise ModelNotReadyError(
                    chosen_adapter.load_error or f"Model '{chosen_adapter.mode}' is not loaded."
                )

            self._adapter = chosen_adapter
            seq_len = int(sequence_length if sequence_length is not None else Config.SEQUENCE_LENGTH)
            shift = int(window_shift if window_shift is not None else Config.SLIDING_WINDOW_SHIFT)
            thresh = float(
                confidence_threshold if confidence_threshold is not None else Config.CONFIDENCE_THRESHOLD
            )
            consec = int(
                consecutive_clips_required
                if consecutive_clips_required is not None
                else Config.CONSECUTIVE_CLIPS_REQUIRED
            )
            if cooldown_seconds is not None:
                self._cooldown = AlertCooldownManager(cooldown_seconds=float(cooldown_seconds))

            self._stop_event.clear()
            self.source = str(source)
            self.camera_id = str(camera_id or f"camera_{source}")
            self.started_at = datetime.now(timezone.utc).isoformat()
            self.frame_count = 0
            self.clip_count = 0
            self.latest_result = None
            self._results_buffer = []
            self._latest_alert = None
            self._alert_status = "idle"
            self._detection_status = "monitoring"
            self._confirmed_anomaly = False
            self._last_error = None

            self._buffer = ThreadSafeFrameBuffer(maxsize=Config.FRAME_BUFFER_SIZE)
            self._window = SlidingWindowProcessor(sequence_length=seq_len, window_shift=shift)
            self._validator = ConfidenceValidator(
                confidence_threshold=thresh,
                consecutive_clips_required=consec,
                anomaly_classes=chosen_adapter.anomaly_classes,
            )
            self._recorder = EventClipRecorder(
                events_dir=Config.EVENTS_FOLDER,
                fps=Config.EVENT_CLIP_FPS,
                pre_event_seconds=Config.PRE_EVENT_SECONDS,
                post_event_seconds=Config.POST_EVENT_SECONDS,
            )
            self._capture = CameraCapture(
                source=source,
                frame_buffer=self._buffer,
                buffer_size=Config.FRAME_BUFFER_SIZE,
                target_fps=Config.TARGET_CAPTURE_FPS,
                reconnect_delay=Config.CAMERA_RECONNECT_DELAY,
                max_reconnect_attempts=Config.CAMERA_MAX_RECONNECT_ATTEMPTS,
                capture_factory=capture_factory or self._capture_factory,
            )

            self.active = True
            self._capture.start()
            self._worker_thread = threading.Thread(
                target=self._inference_loop,
                name=f"InferenceWorker-{self.camera_id}",
                daemon=True,
            )
            self._worker_thread.start()
            logger.info(
                "Live monitoring pipeline started: source=%s, camera_id=%s, model=%s",
                self.source,
                self.camera_id,
                chosen_adapter.mode,
            )
            return True

    def stop(self, timeout: float = 5.0) -> bool:
        with self._lock:
            if not self.active and self._worker_thread is None and self._capture is None:
                return False
            self._stop_event.set()
            capture = self._capture
            worker = self._worker_thread
            validator = self._validator
            recorder = self._recorder

        if capture is not None:
            capture.stop(timeout=timeout)
        if worker is not None and worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=timeout)
        if validator is not None:
            validator.reset()
        if recorder is not None:
            recorder.flush_all(timeout=timeout)

        self._notifications.stop_alarm()

        with self._lock:
            self.active = False
            self._worker_thread = None
            self._detection_status = "idle"
            self._confirmed_anomaly = False
        logger.info("Live monitoring pipeline stopped.")
        return True

    def stop_alarm(self) -> None:
        """Safely stop/reset any active audible alarm."""
        self._notifications.stop_alarm()

    def push_result(self, result: Dict[str, Any]) -> None:
        with self._lock:
            self.latest_result = result
            self._results_buffer.append(result)
            if len(self._results_buffer) > 500:
                self._results_buffer = self._results_buffer[-500:]

    def pop_results(self) -> List[Dict[str, Any]]:
        with self._lock:
            results = list(self._results_buffer)
            self._results_buffer.clear()
            return results

    def get_status(self) -> Dict[str, Any]:
        capture_stats = self._capture.get_stats() if self._capture else None
        camera_status = capture_stats["status"] if capture_stats else "disconnected"
        with self._lock:
            adapter_info = self._adapter.get_info() if self._adapter else None
            return {
                "active": self.active,
                "source": self.source,
                "camera_id": self.camera_id,
                "camera_status": camera_status,
                "capture": capture_stats,
                "frame_count": self.frame_count,
                "clip_count": self.clip_count,
                "started_at": self.started_at,
                "latest_result": self.latest_result,
                "detection_status": self._detection_status,
                "alert_status": self._alert_status,
                "confirmed_anomaly": self._confirmed_anomaly,
                "latest_alert": self._latest_alert,
                "model_mode": adapter_info["mode"] if adapter_info else Config.MODEL_MODE,
                "is_dummy": adapter_info["is_dummy"] if adapter_info else (Config.MODEL_MODE == "dummy"),
                "model_loaded": bool(adapter_info and adapter_info["is_trained"]) or is_model_loaded(),
                "alarm_active": self._notifications.alarm.is_playing,
                "last_error": self._last_error,
            }

    def get_annotated_jpeg(self) -> Optional[bytes]:
        """Encode the latest captured frame with live detection overlay as JPEG bytes."""
        if not self.active or self._capture is None:
            return None
        frame = self._capture.get_latest_frame()
        if frame is None:
            return None

        annotated = frame.copy()
        status = self.get_status()
        latest = status.get("latest_result") or {}
        pred_class = latest.get("class", "Analyzing...")
        conf = latest.get("confidence")
        conf_text = f"{float(conf) * 100:.1f}%" if isinstance(conf, (int, float)) else "--"
        confirmed = bool(status.get("confirmed_anomaly"))
        cam_status = status.get("camera_status", "unknown")
        det_status = status.get("detection_status", "idle")
        alert_status = status.get("alert_status", "idle")

        h, w = annotated.shape[:2]
        banner_color = (24, 24, 200) if confirmed else (24, 24, 24)
        cv2.rectangle(annotated, (0, 0), (w, min(58, h)), banner_color, -1)
        line1 = f"{pred_class} ({conf_text}) | Cam: {cam_status}"
        line2 = f"Detection: {det_status} | Alert: {alert_status}"
        cv2.putText(annotated, line1, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(annotated, line2, (10, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (220, 220, 220), 1, cv2.LINE_AA)

        if confirmed:
            cv2.rectangle(annotated, (2, 2), (w - 3, h - 3), (0, 0, 255), 3)

        ok, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok:
            return None
        return buf.tobytes()

    def _process_clip(self, clip: SlidingWindowClip) -> None:
        assert self._adapter is not None
        assert self._validator is not None
        assert self._recorder is not None

        cam_id = self.camera_id or str(self.source or "default")
        prediction = self._adapter.predict_clip(clip.frames)
        streams = prediction.get("stream_probabilities") or {}
        raw_class = prediction["class"]
        reported_class = raw_class
        if raw_class in self._adapter.anomaly_classes and float(prediction["confidence"]) < self._validator.confidence_threshold:
            # Below the existing confirmation threshold, do not call it violence.
            reported_class = "Uncertain"
        logger.info(
            "Live inference window | camera=%s | clip=%d | frames=%d | mode=%s | "
            "rgb=%s | flow=%s | fusion_weights=%s | fused=%s | final=%s raw=%s (%.4f) | at=%s",
            cam_id,
            clip.clip_index,
            len(clip.frames),
            self._adapter.mode,
            streams.get("rgb"),
            streams.get("flow"),
            prediction.get("fusion_weights"),
            prediction["all_probabilities"],
            reported_class,
            raw_class,
            float(prediction["confidence"]),
            datetime.now(timezone.utc).isoformat(),
        )

        outcome = self._validator.evaluate(
            raw_class,
            float(prediction["confidence"]),
        )
        if not outcome.confirmed and self._notifications.alarm.is_playing:
            # Violence rate dropped: stop the repeating alarm.
            self._notifications.alarm.reset()

        alert_record: Optional[Dict[str, Any]] = None
        alert_status = "idle"

        if outcome.confirmed:
            allowed, remaining = self._cooldown.try_acquire(cam_id, outcome.predicted_class)
            if allowed:
                alert_status = "triggered"
                event_id = generate_event_id()

                def _on_clip_saved(eid: str, path: str, written: int) -> None:
                    update_alert(eid, {
                        "clip_path": path,
                        "clip_status": "saved",
                        "clip_frame_count": written,
                    })

                _, clip_path = self._recorder.start_recording(
                    event_id=event_id,
                    clip_frames=clip.frames,
                    clip_end_frame_index=clip.end_frame,
                    on_complete=_on_clip_saved,
                )

                event_payload = {
                    "event_id": event_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "camera_id": cam_id,
                    "source": self.source,
                    "anomaly_type": outcome.predicted_class,
                    "confidence": outcome.confidence,
                    "threshold": outcome.threshold,
                    "consecutive_clips": outcome.consecutive_count,
                    "clip_path": clip_path,
                }
                notif_status = self._notifications.notify(event_payload)
                alert_record = generate_alert(
                    detection_id=f"live-{clip.end_frame}",
                    detection_class=outcome.predicted_class,
                    confidence=outcome.confidence,
                    filename=f"live_source_{self.source}",
                    event_id=event_id,
                    camera_id=cam_id,
                    source=self.source,
                    threshold=outcome.threshold,
                    consecutive_clips=outcome.consecutive_count,
                    alert_status="triggered",
                    notification_status=notif_status,
                    clip_path=clip_path,
                    clip_status="recording" if self._recorder.post_event_seconds > 0 else "saved",
                )
            else:
                alert_status = "cooldown_active"
        else:
            in_cd, _ = self._cooldown.is_in_cooldown(cam_id, outcome.predicted_class)
            alert_status = "cooldown_active" if in_cd else "idle"

        with self._lock:
            self.clip_count += 1
            self._detection_status = outcome.status
            self._confirmed_anomaly = outcome.confirmed
            self._alert_status = alert_status
            if alert_record is not None:
                self._latest_alert = alert_record

        if alert_record is not None:
            self._dispatch_personal_notifications(alert_record)

        camera_status = self._capture.status if self._capture else "disconnected"
        result: Dict[str, Any] = {
            "frame": clip.end_frame,
            "clip_index": clip.clip_index,
            "start_frame": clip.start_frame,
            "end_frame": clip.end_frame,
            "class": reported_class,
            "raw_class": raw_class,
            "confidence": prediction["confidence"],
            "probabilities": prediction["all_probabilities"],
            "stream_probabilities": prediction.get("stream_probabilities"),
            "fusion_weights": prediction.get("fusion_weights"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model_loaded": bool(self._adapter.is_trained),
            "is_dummy": bool(self._adapter.is_dummy),
            "model_mode": self._adapter.mode,
            "detection_status": outcome.status,
            "confirmed_anomaly": outcome.confirmed,
            "consecutive_count": outcome.consecutive_count,
            "consecutive_required": outcome.required_clips,
            "threshold": outcome.threshold,
            "alert_status": alert_status,
            "camera_status": camera_status,
            "camera_id": cam_id,
            "alarm_active": self._notifications.alarm.is_playing,
            "alert_id": alert_record["id"] if alert_record else None,
            "clip_path": alert_record.get("clip_path") if alert_record else None,
        }
        self.push_result(result)

    def _dispatch_personal_notifications(self, alert: Dict[str, Any]) -> None:
        """Fan out an alert to associated accounts; never affects monitoring."""
        try:
            if __package__ and __package__.startswith("backend."):
                from .account_service import notify_camera_alert
                from .emergency_notification_service import enqueue_alert
            else:
                from services.account_service import notify_camera_alert
                from services.emergency_notification_service import enqueue_alert
        except Exception:
            logger.warning("Personal notification modules unavailable.", exc_info=True)
            return

        try:
            notify_camera_alert(alert)
        except Exception:
            logger.warning("In-app notification dispatch failed.", exc_info=True)

        try:
            # Queue only: delivery happens on the notification worker.
            enqueue_alert(alert)
        except Exception:
            logger.warning("Emergency notification dispatch failed.", exc_info=True)

    def _inference_loop(self) -> None:
        """Worker thread: consume buffered frames -> sliding window -> model -> alerts."""
        assert self._buffer is not None
        assert self._window is not None
        assert self._recorder is not None

        try:
            while not self._stop_event.is_set():
                item = self._buffer.get(timeout=0.25)
                if item is None:
                    if self._buffer.closed:
                        break
                    # Check if capture exited unexpectedly
                    if self._capture is not None and not self._capture.is_running and self._capture.status == "disconnected":
                        with self._lock:
                            self._last_error = self._capture.get_stats().get("last_error")
                        break
                    continue

                with self._lock:
                    self.frame_count = item.frame_index

                self._recorder.push_frame(item.frame, item.frame_index)
                clip = self._window.add_frame(item)
                if clip is not None:
                    self._process_clip(clip)
        except Exception as exc:
            logger.error("Inference worker error: %s", exc, exc_info=True)
            with self._lock:
                self._last_error = str(exc)
        finally:
            with self._lock:
                self.active = False
            if self._validator is not None:
                self._validator.reset()
            if self._capture is not None:
                self._capture.stop(timeout=2.0)
            if self._recorder is not None:
                self._recorder.flush_all(timeout=5.0)
