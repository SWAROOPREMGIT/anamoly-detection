"""
Sliding-window frame processor for real-time clip assembly.

Groups incoming frames into fixed-length overlapping sequences:
    - Default sequence_length = 16
    - Default window_shift = 8 (overlap = 8)
    - Clip 1: frames 1-16
    - Clip 2: frames 9-24
    - Clip 3: frames 17-32
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Optional, Union

import numpy as np

if __package__ and __package__.startswith("backend."):
    from .camera_capture import CapturedFrame
else:
    from services.camera_capture import CapturedFrame


@dataclass(frozen=True)
class SlidingWindowClip:
    """A single fixed-length sequence produced by the sliding window."""

    clip_index: int
    frames: List[np.ndarray]
    start_frame: int
    end_frame: int
    timestamp: float


class SlidingWindowProcessor:
    """
    Stateful sliding-window builder for real-time video frame streams.

    Supports raw BGR numpy frames or CapturedFrame objects and emits
    SlidingWindowClip objects whenever ``sequence_length`` frames are
    available, advancing by ``window_shift`` frames after each clip.
    """

    def __init__(
        self,
        sequence_length: int = 16,
        window_shift: int = 8,
    ) -> None:
        if sequence_length < 1:
            raise ValueError("sequence_length must be >= 1")
        if window_shift < 1 or window_shift > sequence_length:
            raise ValueError("window_shift must satisfy 1 <= window_shift <= sequence_length")

        self.sequence_length = int(sequence_length)
        self.window_shift = int(window_shift)
        self.overlap = self.sequence_length - self.window_shift

        self._frames: List[np.ndarray] = []
        self._frame_indices: List[int] = []
        self._frame_timestamps: List[float] = []
        self._clip_count: int = 0
        self._total_frames_seen: int = 0

    @property
    def buffered_count(self) -> int:
        return len(self._frames)

    @property
    def clip_count(self) -> int:
        return self._clip_count

    def reset(self) -> None:
        """Clear accumulated frames and counters."""
        self._frames.clear()
        self._frame_indices.clear()
        self._frame_timestamps.clear()
        self._clip_count = 0
        self._total_frames_seen = 0

    def add_frame(
        self,
        frame_input: Union[CapturedFrame, np.ndarray],
        frame_index: Optional[int] = None,
        timestamp: Optional[float] = None,
    ) -> Optional[SlidingWindowClip]:
        """
        Push a single frame into the sliding window.

        Returns:
            SlidingWindowClip when a full window is ready, otherwise None.
        """
        if isinstance(frame_input, CapturedFrame):
            frame = frame_input.frame
            idx = frame_input.frame_index
            ts = frame_input.timestamp
        else:
            frame = frame_input
            self._total_frames_seen += 1
            idx = frame_index if frame_index is not None else self._total_frames_seen
            ts = timestamp if timestamp is not None else time.time()

        self._frames.append(frame)
        self._frame_indices.append(idx)
        self._frame_timestamps.append(ts)

        if len(self._frames) < self.sequence_length:
            return None

        clip_frames = list(self._frames[: self.sequence_length])
        start_frame = self._frame_indices[0]
        end_frame = self._frame_indices[self.sequence_length - 1]
        clip_timestamp = self._frame_timestamps[self.sequence_length - 1]

        # Shift window forward by window_shift frames, keeping overlap frames.
        del self._frames[: self.window_shift]
        del self._frame_indices[: self.window_shift]
        del self._frame_timestamps[: self.window_shift]

        self._clip_count += 1
        return SlidingWindowClip(
            clip_index=self._clip_count,
            frames=clip_frames,
            start_frame=start_frame,
            end_frame=end_frame,
            timestamp=clip_timestamp,
        )

    def process_batch(
        self,
        frames: List[Union[CapturedFrame, np.ndarray]],
    ) -> List[SlidingWindowClip]:
        """Feed a list of frames and return all emitted clips in order."""
        clips: List[SlidingWindowClip] = []
        for item in frames:
            clip = self.add_frame(item)
            if clip is not None:
                clips.append(clip)
        return clips
