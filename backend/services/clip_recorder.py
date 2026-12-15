"""
Event clip recorder for confirmed anomaly incidents.

Preserves a rolling pre-event frame buffer, continues capturing frames for a
configurable post-event duration, and writes playable video clips into an
organized date-partitioned directory.
"""

from __future__ import annotations

import logging
import os
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

logger = logging.getLogger(__name__)


def generate_event_id() -> str:
    """Generate a unique event identifier."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"evt_{stamp}_{uuid.uuid4().hex[:8]}"


@dataclass
class _ActiveRecording:
    event_id: str
    output_path: str
    fps: float
    frames: List[np.ndarray]
    last_frame_index: int
    post_frames_remaining: int
    on_complete: Optional[Callable[[str, str, int], None]] = None
    completed: bool = False
    written_frames: int = 0
    error: Optional[str] = None
    done_event: threading.Event = field(default_factory=threading.Event)


class EventClipRecorder:
    """
    Thread-safe pre/post-event video clip recorder using OpenCV VideoWriter.
    """

    def __init__(
        self,
        events_dir: Optional[str] = None,
        fps: float = 15.0,
        pre_event_seconds: float = 3.0,
        post_event_seconds: float = 5.0,
    ) -> None:
        self.events_dir = events_dir or Config.EVENTS_FOLDER
        self.fps = max(1.0, float(fps))
        self.pre_event_seconds = max(0.0, float(pre_event_seconds))
        self.post_event_seconds = max(0.0, float(post_event_seconds))

        self._max_pre_frames = max(1, int(round(self.pre_event_seconds * self.fps))) if self.pre_event_seconds > 0 else 0
        self._post_frames_target = max(0, int(round(self.post_event_seconds * self.fps)))

        self._lock = threading.Lock()
        self._pre_buffer: Deque[Tuple[int, np.ndarray]] = deque(
            maxlen=self._max_pre_frames if self._max_pre_frames > 0 else 1
        )
        self._active: Dict[str, _ActiveRecording] = {}
        self._completed: Dict[str, _ActiveRecording] = {}
        self._all_recordings: Dict[str, _ActiveRecording] = {}
        self._writer_threads: List[threading.Thread] = []

    def push_frame(self, frame: np.ndarray, frame_index: int) -> None:
        """
        Record a new incoming BGR frame into the pre-event buffer and any
        active post-event recording sessions.
        """
        to_finalize: List[_ActiveRecording] = []
        frame_copy = frame.copy()

        with self._lock:
            if self._max_pre_frames > 0:
                self._pre_buffer.append((frame_index, frame_copy))

            for rec in self._active.values():
                if rec.post_frames_remaining > 0 and frame_index > rec.last_frame_index:
                    rec.frames.append(frame_copy)
                    rec.last_frame_index = frame_index
                    rec.post_frames_remaining -= 1
                    if rec.post_frames_remaining == 0:
                        to_finalize.append(rec)

            for rec in to_finalize:
                self._active.pop(rec.event_id, None)

        for rec in to_finalize:
            self._finalize_async(rec)

    def start_recording(
        self,
        *,
        event_id: Optional[str] = None,
        clip_frames: Optional[List[np.ndarray]] = None,
        clip_end_frame_index: int = 0,
        on_complete: Optional[Callable[[str, str, int], None]] = None,
        sync_write: bool = False,
    ) -> Tuple[str, str]:
        """
        Start recording an event clip combining pre-event footage, the
        triggering clip frames, and upcoming post-event frames.

        Returns:
            (event_id, planned_output_path)
        """
        evt_id = event_id or generate_event_id()
        date_dir = os.path.join(
            self.events_dir,
            datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        )
        os.makedirs(date_dir, exist_ok=True)
        output_path = os.path.join(date_dir, f"{evt_id}.mp4")

        with self._lock:
            pre_items = list(self._pre_buffer) if self._max_pre_frames > 0 else []

        combined_frames: List[np.ndarray] = []
        seen_pre_count = len(pre_items)
        # Keep pre-event frames that precede the triggering clip (or all pre-buffer frames)
        if clip_frames:
            cutoff_idx = max(0, clip_end_frame_index - len(clip_frames) + 1)
            for idx, frm in pre_items:
                if idx < cutoff_idx:
                    combined_frames.append(frm)
            for frm in clip_frames:
                combined_frames.append(frm.copy())
            last_idx = max(clip_end_frame_index, pre_items[-1][0] if pre_items else 0)
        else:
            combined_frames.extend(frm for _, frm in pre_items)
            last_idx = pre_items[-1][0] if pre_items else 0

        logger.debug(
            "Event %s recording initialized: pre_buffer=%d, initial_frames=%d, post_target=%d",
            evt_id,
            seen_pre_count,
            len(combined_frames),
            self._post_frames_target,
        )

        rec = _ActiveRecording(
            event_id=evt_id,
            output_path=output_path,
            fps=self.fps,
            frames=combined_frames,
            last_frame_index=last_idx,
            post_frames_remaining=self._post_frames_target,
            on_complete=on_complete,
        )

        with self._lock:
            self._all_recordings[evt_id] = rec

        if rec.post_frames_remaining == 0:
            if sync_write:
                self._write_recording(rec)
                return evt_id, rec.output_path
            self._finalize_async(rec)
            return evt_id, rec.output_path

        with self._lock:
            self._active[evt_id] = rec
        return evt_id, output_path

    def flush_all(self, timeout: float = 10.0) -> List[str]:
        """Finalize all pending active recordings (e.g., on monitoring stop)."""
        with self._lock:
            pending = list(self._active.values())
            self._active.clear()

        for rec in pending:
            self._write_recording(rec)

        with self._lock:
            threads = [t for t in self._writer_threads if t.is_alive()]

        for thread in threads:
            thread.join(timeout=timeout)

        return [rec.output_path for rec in pending if rec.completed]

    def get_recording_status(self, event_id: str) -> Optional[Dict[str, object]]:
        with self._lock:
            rec = self._all_recordings.get(event_id)
            if rec is None:
                return None
            return {
                "event_id": rec.event_id,
                "output_path": rec.output_path,
                "completed": rec.completed,
                "written_frames": rec.written_frames,
                "post_frames_remaining": rec.post_frames_remaining,
                "error": rec.error,
            }

    def wait_for_recording(self, event_id: str, timeout: float = 10.0) -> bool:
        with self._lock:
            rec = self._all_recordings.get(event_id)
        if rec is None:
            return False
        return rec.done_event.wait(timeout=timeout)

    def reset(self) -> None:
        self.flush_all()
        with self._lock:
            self._pre_buffer.clear()

    def _finalize_async(self, rec: _ActiveRecording) -> None:
        thread = threading.Thread(
            target=self._write_recording,
            args=(rec,),
            name=f"ClipWriter-{rec.event_id}",
            daemon=True,
        )
        with self._lock:
            self._writer_threads = [t for t in self._writer_threads if t.is_alive()]
            self._writer_threads.append(thread)
        thread.start()

    def _write_recording(self, rec: _ActiveRecording) -> None:
        try:
            if not rec.frames:
                rec.error = "No frames available to write event clip."
                logger.warning("Skipping empty event clip %s", rec.event_id)
                return

            first_h, first_w = rec.frames[0].shape[:2]
            if first_h <= 0 or first_w <= 0:
                rec.error = "Invalid frame dimensions."
                return

            path = rec.output_path
            os.makedirs(os.path.dirname(path), exist_ok=True)
            writer = cv2.VideoWriter(
                path,
                cv2.VideoWriter_fourcc(*"mp4v"),
                rec.fps,
                (first_w, first_h),
            )
            if not writer.isOpened():
                writer.release()
                # Fallback to MJPG AVI if mp4v codec is unavailable
                path = os.path.splitext(rec.output_path)[0] + ".avi"
                rec.output_path = path
                writer = cv2.VideoWriter(
                    path,
                    cv2.VideoWriter_fourcc(*"MJPG"),
                    rec.fps,
                    (first_w, first_h),
                )

            if not writer.isOpened():
                writer.release()
                raise RuntimeError(f"OpenCV VideoWriter failed to open for {path}")

            written = 0
            try:
                for frm in rec.frames:
                    if frm.shape[1] != first_w or frm.shape[0] != first_h:
                        frm = cv2.resize(frm, (first_w, first_h))
                    if frm.dtype != np.uint8:
                        frm = np.clip(frm, 0, 255).astype(np.uint8)
                    writer.write(frm)
                    written += 1
            finally:
                writer.release()

            rec.written_frames = written
            rec.completed = True
            logger.info(
                "Saved event clip %s (%d frames @ %.1ffps) -> %s",
                rec.event_id,
                written,
                rec.fps,
                rec.output_path,
            )
            if rec.on_complete is not None:
                try:
                    rec.on_complete(rec.event_id, rec.output_path, written)
                except Exception as exc:
                    logger.warning("Clip completion callback failed for %s: %s", rec.event_id, exc)
        except Exception as exc:
            rec.error = str(exc)
            logger.error("Failed to save event clip %s: %s", rec.event_id, exc, exc_info=True)
        finally:
            with self._lock:
                self._completed[rec.event_id] = rec
            rec.done_event.set()
