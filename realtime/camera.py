"""
Threaded OpenCV video capture for USB webcams, RTSP streams, and video files.

Captures frames on a dedicated background thread so slow model inference never
blocks or drops incoming camera frames, and automatically attempts reconnection
if a live stream disconnects.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Deque, Optional, Tuple, Union

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class CameraStatus(str, Enum):
    """Connection state of the video stream."""

    INITIALIZING = "INITIALIZING"
    CONNECTED = "CONNECTED"
    RECONNECTING = "RECONNECTING"
    DISCONNECTED = "DISCONNECTED"
    EOF = "EOF"


@dataclass
class FramePacket:
    """Thread-safe container for a captured BGR frame and metadata."""

    frame: np.ndarray
    frame_index: int
    captured_at: float


class VideoCameraStream:
    """
    Threaded video capture supporting USB webcams, RTSP URLs, and local video files.

    Live streams keep a bounded rolling queue (dropping old unread frames only if the
    consumer falls behind `max_queue`) while exposing `get_latest_frame()` for
    non-blocking HUD display. Video files preserve all frames sequentially until EOF.
    """

    def __init__(
        self,
        source: Union[int, str],
        capture_factory: Callable[[Union[int, str]], cv2.VideoCapture] = cv2.VideoCapture,
        max_queue: int = 32,
        reconnect_delay_seconds: float = 2.0,
        max_reconnect_attempts: int = 0,
        pace_file_fps: bool = False,
    ) -> None:
        self.raw_source = source
        self.source: Union[int, str] = (
            int(source) if isinstance(source, str) and source.isdigit() else source
        )
        self.is_file: bool = isinstance(self.source, str) and Path(self.source).is_file()
        self._capture_factory = capture_factory
        self._reconnect_delay = max(0.05, reconnect_delay_seconds)
        self._max_reconnect_attempts = max_reconnect_attempts
        self._pace_file_fps = pace_file_fps

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._queue: Deque[FramePacket] = deque(maxlen=max_queue)
        self._latest: Optional[FramePacket] = None

        self.status: CameraStatus = CameraStatus.INITIALIZING
        self.fps: float = 25.0
        self.width: int = 640
        self.height: int = 480
        self.frames_captured: int = 0
        self.reconnect_count: int = 0
        self.last_error: Optional[str] = None

        self._cap: Optional[cv2.VideoCapture] = None
        self._thread: Optional[threading.Thread] = None

    def _open_capture(self) -> bool:
        """Open the underlying OpenCV VideoCapture and query stream properties."""
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

        cap = self._capture_factory(self.source)
        if cap is None or not cap.isOpened():
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
            self.last_error = f"Unable to open camera source: {self.raw_source}"
            return False

        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self.fps = raw_fps if 1.0 <= raw_fps <= 120.0 else 25.0
        self.width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        self.height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 480)
        self._cap = cap
        self.status = CameraStatus.CONNECTED
        self.last_error = None
        logger.info(
            "Camera connected (%s) %dx%d @ %.1f FPS",
            self.raw_source,
            self.width,
            self.height,
            self.fps,
        )
        return True

    def start(self) -> "VideoCameraStream":
        """Open the video source (if initially available) and start the reader thread."""
        if not self._open_capture():
            if self.is_file:
                self.status = CameraStatus.DISCONNECTED
                raise RuntimeError(self.last_error or f"Failed to open {self.raw_source}")
            # Live streams attempt reconnection in background thread
            self.status = CameraStatus.RECONNECTING
            logger.warning("%s — will retry in background.", self.last_error)

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._capture_loop, name="CameraCaptureThread", daemon=True
        )
        self._thread.start()
        return self

    def _attempt_reconnect(self) -> bool:
        """Attempt to reconnect a disconnected live stream."""
        attempts = 0
        while not self._stop_event.is_set():
            attempts += 1
            self.reconnect_count += 1
            self.status = CameraStatus.RECONNECTING
            logger.warning(
                "Reconnecting to %s (attempt %d)...", self.raw_source, attempts
            )
            if self._open_capture():
                return True
            if self._max_reconnect_attempts > 0 and attempts >= self._max_reconnect_attempts:
                self.status = CameraStatus.DISCONNECTED
                logger.error(
                    "Exceeded max reconnect attempts (%d) for %s.",
                    self._max_reconnect_attempts,
                    self.raw_source,
                )
                return False
            self._stop_event.wait(self._reconnect_delay)
        return False

    def _capture_loop(self) -> None:
        frame_interval = 1.0 / self.fps if (self.is_file and self._pace_file_fps) else 0.0
        try:
            while not self._stop_event.is_set():
                if self._cap is None or not self._cap.isOpened():
                    if self.is_file or not self._attempt_reconnect():
                        break
                    continue

                if self.is_file:
                    with self._lock:
                        queue_full = len(self._queue) >= (self._queue.maxlen or 32)
                    if queue_full:
                        time.sleep(0.005)
                        continue

                ok, frame = self._cap.read()
                if not ok or frame is None:
                    if self.is_file:
                        self.status = CameraStatus.EOF
                        break
                    logger.warning("Frame read failed on %s; reconnecting.", self.raw_source)
                    if not self._attempt_reconnect():
                        break
                    continue

                self.frames_captured += 1
                packet = FramePacket(
                    frame=frame,
                    frame_index=self.frames_captured,
                    captured_at=time.monotonic(),
                )
                with self._lock:
                    self._latest = packet
                    self._queue.append(packet)

                if frame_interval > 0:
                    time.sleep(frame_interval)
        finally:
            self._release_capture()

    def _release_capture(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

    def read(self, timeout: float = 1.0) -> Tuple[bool, Optional[np.ndarray]]:
        """Pop the next queued frame in FIFO order, waiting up to `timeout` seconds."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self._stop_event.is_set():
            with self._lock:
                if self._queue:
                    return True, self._queue.popleft().frame
                if self.status in (CameraStatus.EOF, CameraStatus.DISCONNECTED):
                    return False, None
            time.sleep(0.005)
        return False, None

    def get_latest_frame(self) -> Optional[np.ndarray]:
        """Return a copy of the most recently captured frame without dequeuing."""
        with self._lock:
            return None if self._latest is None else self._latest.frame.copy()

    def stop(self) -> None:
        """Stop the capture thread and release camera resources cleanly."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._release_capture()
        if self.status not in (CameraStatus.EOF,):
            self.status = CameraStatus.DISCONNECTED
        logger.info("Camera stream stopped (%s).", self.raw_source)
