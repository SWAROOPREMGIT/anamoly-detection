"""
Thread-safe sliding-window frame buffer for real-time clip construction.

Default configuration:
    - window_size = 16 frames
    - stride = 8 frames (50% overlap between consecutive clips)
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Deque, List, Optional

import numpy as np


class SlidingWindowBuffer:
    """
    Maintains an ordered rolling window of BGR frames and emits 16-frame clips
    every `stride` new frames once at least `window_size` frames are buffered.

    Also retains a longer `pre_event` history buffer for event clip recording.
    """

    def __init__(
        self,
        window_size: int = 16,
        stride: int = 8,
        pre_event_maxlen: int = 48,
    ) -> None:
        if window_size < 1:
            raise ValueError("window_size must be >= 1")
        if stride < 1:
            raise ValueError("stride must be >= 1")

        self.window_size = window_size
        self.stride = stride
        self._lock = threading.Lock()
        self._window: Deque[np.ndarray] = deque(maxlen=window_size)
        self._pre_event: Deque[np.ndarray] = deque(
            maxlen=max(pre_event_maxlen, window_size)
        )
        self._frames_since_emit: int = 0
        self._emitted_clips: int = 0

    def push(self, frame_bgr: np.ndarray) -> Optional[List[np.ndarray]]:
        """
        Append a single BGR frame in chronological order.

        Returns:
            A list of `window_size` ordered BGR frames whenever a new clip is ready
            (first at `window_size` frames, then every `stride` frames), else None.
        """
        with self._lock:
            self._window.append(frame_bgr)
            self._pre_event.append(frame_bgr)
            self._frames_since_emit += 1

            if len(self._window) < self.window_size:
                return None

            # Emit first clip immediately at frame `window_size`, then every `stride` frames
            if self._emitted_clips == 0 or self._frames_since_emit >= self.stride:
                self._frames_since_emit = 0
                self._emitted_clips += 1
                return list(self._window)

            return None

    def get_recent_frames(self) -> List[np.ndarray]:
        """Return an ordered snapshot of recent frames for event clip recording."""
        with self._lock:
            return list(self._pre_event)

    def __len__(self) -> int:
        with self._lock:
            return len(self._window)

    def reset(self) -> None:
        """Clear all buffered frames and counters."""
        with self._lock:
            self._window.clear()
            self._pre_event.clear()
            self._frames_since_emit = 0
            self._emitted_clips = 0
