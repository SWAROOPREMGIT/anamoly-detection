"""
Real-time camera capture module with thread-safe frame buffering.

Supports USB webcams (by index) and RTSP streams in a dedicated background
thread, decoupled from model inference via a synchronized bounded frame buffer
with backpressure and safe disconnect/reconnect handling.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Deque, Dict, Optional, Tuple, Union

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class BufferFullError(queue.Full):
    """Raised when a bounded frame buffer times out waiting for consumer space."""


@dataclass(frozen=True)
class CapturedFrame:
    """Immutable container for a single captured video frame and metadata."""

    frame: np.ndarray
    frame_index: int
    timestamp: float
    source: str


def normalize_camera_source(source: Union[str, int]) -> Union[str, int]:
    """Convert numeric strings like '0' into integer webcam indices."""
    if isinstance(source, int):
        return source
    text = str(source).strip()
    if text.isdigit():
        return int(text)
    return text


class ThreadSafeFrameBuffer:
    """
    Thread-safe bounded FIFO frame queue using Condition synchronization
    and blocking backpressure instead of silent frame drops.
    """

    def __init__(self, maxsize: int = 64) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize must be positive")
        self._maxsize = maxsize
        self._buffer: Deque[CapturedFrame] = deque()
        self._condition = threading.Condition()
        self._closed = False
        self._total_enqueued = 0
        self._total_dequeued = 0
        self._backpressure_waits = 0

    @property
    def maxsize(self) -> int:
        return self._maxsize

    @property
    def closed(self) -> bool:
        with self._condition:
            return self._closed

    def __len__(self) -> int:
        with self._condition:
            return len(self._buffer)

    def put(self, item: CapturedFrame, timeout: Optional[float] = None) -> bool:
        """
        Insert a frame into the buffer, waiting if full (backpressure).

        Returns:
            True if enqueued, False if the buffer was closed before insertion.

        Raises:
            BufferFullError: if timeout expires while buffer remains full.
        """
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._condition:
            while len(self._buffer) >= self._maxsize and not self._closed:
                self._backpressure_waits += 1
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise BufferFullError("Frame buffer is full; backpressure timeout.")
                    self._condition.wait(timeout=remaining)
                else:
                    self._condition.wait()

            if self._closed:
                return False

            self._buffer.append(item)
            self._total_enqueued += 1
            self._condition.notify_all()
            return True

    def get(self, timeout: Optional[float] = None) -> Optional[CapturedFrame]:
        """
        Remove and return the oldest frame, waiting until available or closed.

        Returns:
            CapturedFrame, or None if timeout elapsed or buffer is closed and empty.
        """
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._condition:
            while not self._buffer and not self._closed:
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None
                    self._condition.wait(timeout=remaining)
                else:
                    self._condition.wait()

            if not self._buffer:
                return None

            item = self._buffer.popleft()
            self._total_dequeued += 1
            self._condition.notify_all()
            return item

    def close(self) -> None:
        """Close the buffer and wake any blocked producer or consumer threads."""
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    def reset(self) -> None:
        """Reopen and clear the buffer for a new capture session."""
        with self._condition:
            self._buffer.clear()
            self._closed = False
            self._total_enqueued = 0
            self._total_dequeued = 0
            self._backpressure_waits = 0
            self._condition.notify_all()

    def stats(self) -> Dict[str, int]:
        """Return synchronization and backpressure metrics."""
        with self._condition:
            return {
                "queued": len(self._buffer),
                "maxsize": self._maxsize,
                "total_enqueued": self._total_enqueued,
                "total_dequeued": self._total_dequeued,
                "backpressure_waits": self._backpressure_waits,
            }


class CameraCapture:
    """
    Dedicated background camera capture manager for USB webcams and RTSP streams.

    Reads frames exclusively on its capture thread and pushes them into a
    ThreadSafeFrameBuffer for downstream processing. Never runs model inference.
    """

    def __init__(
        self,
        source: Union[str, int],
        frame_buffer: Optional[ThreadSafeFrameBuffer] = None,
        buffer_size: int = 64,
        target_fps: float = 15.0,
        reconnect_delay: float = 2.0,
        max_reconnect_attempts: int = 0,
        capture_factory: Optional[Callable[[Any], Any]] = None,
    ) -> None:
        self.raw_source = str(source)
        self.source = normalize_camera_source(source)
        self.frame_buffer = (
            frame_buffer if frame_buffer is not None else ThreadSafeFrameBuffer(maxsize=buffer_size)
        )
        self.target_fps = max(1.0, float(target_fps))
        self.reconnect_delay = max(0.05, float(reconnect_delay))
        self.max_reconnect_attempts = int(max_reconnect_attempts)
        self._capture_factory = capture_factory or cv2.VideoCapture

        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._cap: Optional[Any] = None

        self._status: str = "idle"
        self._frames_captured: int = 0
        self._reconnect_count: int = 0
        self._last_error: Optional[str] = None
        self._last_frame: Optional[np.ndarray] = None
        self._last_frame_at: Optional[float] = None
        self._fps: float = self.target_fps
        self._frame_size: Optional[Tuple[int, int]] = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()

    @property
    def status(self) -> str:
        with self._state_lock:
            return self._status

    def get_latest_frame(self) -> Optional[np.ndarray]:
        """Return a copy of the most recently captured BGR frame, if available."""
        with self._state_lock:
            return None if self._last_frame is None else self._last_frame.copy()

    def get_stats(self) -> Dict[str, Any]:
        """Return thread-safe camera connection and capture metrics."""
        with self._state_lock:
            return {
                "source": self.raw_source,
                "status": self._status,
                "frames_captured": self._frames_captured,
                "reconnect_count": self._reconnect_count,
                "last_error": self._last_error,
                "last_frame_at": self._last_frame_at,
                "fps": self._fps,
                "frame_size": self._frame_size,
                "buffer": self.frame_buffer.stats(),
            }

    def start(self) -> bool:
        """Start the dedicated background capture thread."""
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            self.frame_buffer.reset()
            self._status = "connecting"
            self._frames_captured = 0
            self._reconnect_count = 0
            self._last_error = None
            self._last_frame = None
            self._last_frame_at = None
            self._thread = threading.Thread(
                target=self._capture_loop,
                name=f"CameraCapture-{self.raw_source}",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self, timeout: float = 5.0) -> None:
        """Signal shutdown, unblock buffer waits, join thread, and release resources."""
        self._stop_event.set()
        self.frame_buffer.close()
        thread = self._thread
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=timeout)
        self._release_capture()
        with self._state_lock:
            self._status = "stopped"
            self._thread = None
        logger.info("Camera capture stopped for source %s", self.raw_source)

    def _set_status(self, status: str, error: Optional[str] = None) -> None:
        with self._state_lock:
            self._status = status
            if error is not None:
                self._last_error = error

    def _open_capture(self) -> Optional[Any]:
        """Attempt to open the OpenCV VideoCapture source safely."""
        try:
            cap = self._capture_factory(self.source)
            if cap is None or not cap.isOpened():
                if cap is not None:
                    cap.release()
                return None
            try:
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            try:
                reported_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                if reported_fps > 0:
                    with self._state_lock:
                        self._fps = reported_fps
            except Exception:
                pass
            return cap
        except Exception as exc:
            logger.warning("Failed to open camera source %s: %s", self.raw_source, exc)
            self._set_status("reconnecting", str(exc))
            return None

    def _release_capture(self) -> None:
        cap = self._cap
        self._cap = None
        if cap is not None:
            try:
                cap.release()
            except Exception as exc:
                logger.warning("Error releasing capture for %s: %s", self.raw_source, exc)

    def _handle_disconnect(self, reason: str, failed_attempts: int) -> int:
        """Handle disconnect state and bounded/unbounded reconnection backoff."""
        self._release_capture()
        failed_attempts += 1
        with self._state_lock:
            self._reconnect_count += 1
            self._last_error = reason

        if self.max_reconnect_attempts > 0 and failed_attempts > self.max_reconnect_attempts:
            logger.error(
                "Camera %s exceeded max reconnect attempts (%d): %s",
                self.raw_source,
                self.max_reconnect_attempts,
                reason,
            )
            self._set_status("disconnected", reason)
            return -1

        self._set_status("reconnecting", reason)
        logger.warning(
            "Camera %s disconnected (%s). Reconnecting in %.2fs (attempt %d)...",
            self.raw_source,
            reason,
            self.reconnect_delay,
            failed_attempts,
        )
        self._stop_event.wait(self.reconnect_delay)
        return failed_attempts

    def _capture_loop(self) -> None:
        """Background loop: read frames and push to ThreadSafeFrameBuffer."""
        frame_interval = 1.0 / self.target_fps
        failed_attempts = 0

        try:
            while not self._stop_event.is_set():
                if self._cap is None:
                    self._set_status("connecting" if failed_attempts == 0 else "reconnecting")
                    self._cap = self._open_capture()
                    if self._cap is None:
                        failed_attempts = self._handle_disconnect(
                            f"Unable to open camera source {self.raw_source}",
                            failed_attempts,
                        )
                        if failed_attempts < 0:
                            break
                        continue
                    failed_attempts = 0
                    self._set_status("connected")
                    with self._state_lock:
                        self._last_error = None
                    logger.info("Camera connected: %s", self.raw_source)

                loop_start = time.monotonic()
                try:
                    ok, frame = self._cap.read()
                except Exception as exc:
                    ok, frame = False, None
                    logger.warning("Camera read error on %s: %s", self.raw_source, exc)

                if not ok or frame is None:
                    failed_attempts = self._handle_disconnect(
                        "Camera stream read failed",
                        failed_attempts,
                    )
                    if failed_attempts < 0:
                        break
                    continue

                now = time.time()
                with self._state_lock:
                    self._frames_captured += 1
                    frame_idx = self._frames_captured
                    self._last_frame = frame.copy()
                    self._last_frame_at = now
                    h, w = frame.shape[:2]
                    self._frame_size = (w, h)
                    self._status = "connected"

                captured = CapturedFrame(
                    frame=frame,
                    frame_index=frame_idx,
                    timestamp=now,
                    source=self.raw_source,
                )

                # Backpressure: wait briefly in a loop so stop_event is always responsive
                enqueued = False
                while not self._stop_event.is_set() and not self.frame_buffer.closed:
                    try:
                        enqueued = self.frame_buffer.put(captured, timeout=0.25)
                        break
                    except BufferFullError:
                        continue

                if not enqueued and (self._stop_event.is_set() or self.frame_buffer.closed):
                    break

                elapsed = time.monotonic() - loop_start
                sleep_time = frame_interval - elapsed
                if sleep_time > 0:
                    self._stop_event.wait(sleep_time)
        except Exception as exc:
            logger.error("Unexpected error in camera capture loop %s: %s", self.raw_source, exc, exc_info=True)
            self._set_status("disconnected", str(exc))
        finally:
            self._release_capture()
            self.frame_buffer.close()
            if self.status not in ("disconnected", "stopped"):
                self._set_status("stopped")
