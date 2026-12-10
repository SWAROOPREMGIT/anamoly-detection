"""Shared preprocessing. Used by training (dataset.py) AND by Abhishek's live pipeline.

Pipeline for one clip:
    video -> pick NUM_FRAMES evenly spaced frames -> resize to RESIZE_SIZE (RGB)
          -> crop IMG_SIZE (random for train / center for val+live)
          -> scale to [0,1] -> normalize with MEAN/STD -> array (C, T, H, W)
"""
import cv2
import numpy as np

from config import NUM_FRAMES, RESIZE_SIZE, IMG_SIZE, MEAN, STD


def sample_indices(total_frames, num_frames=NUM_FRAMES):
    """Evenly spaced frame indices across the clip."""
    return np.linspace(0, max(total_frames - 1, 0), num_frames).astype(int)


def resize_rgb(frame_bgr, size=RESIZE_SIZE):
    """OpenCV gives BGR. Convert to RGB and resize. Use this for LIVE frames too."""
    frame = cv2.resize(frame_bgr, (size, size))
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


def read_video_frames(path):
    """Read every frame of a short clip as BGR uint8. Returns list of frames."""
    cap = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames


def sample_frames(path, num_frames=NUM_FRAMES, size=RESIZE_SIZE):
    """Load a video and return NUM_FRAMES RGB frames, shape (T, size, size, 3), uint8."""
    frames = read_video_frames(path)
    if len(frames) == 0:
        raise ValueError(f"Could not read any frames from: {path}")
    idxs = sample_indices(len(frames), num_frames)
    return np.stack([resize_rgb(frames[i], size) for i in idxs])


def center_crop(clip, size=IMG_SIZE):
    """clip: (T, H, W, C) -> (T, size, size, C)."""
    _, h, w, _ = clip.shape
    top, left = (h - size) // 2, (w - size) // 2
    return clip[:, top:top + size, left:left + size]


def normalize(clip):
    """clip: (T, H, W, 3) uint8 RGB -> float32 (3, T, H, W), normalized."""
    clip = clip.astype(np.float32) / 255.0
    clip = (clip - np.array(MEAN, np.float32)) / np.array(STD, np.float32)
    return np.ascontiguousarray(clip.transpose(3, 0, 1, 2))   # (C, T, H, W)


def preprocess_live(frames_bgr):
    """For Abhishek's real-time pipeline.
    frames_bgr: list of NUM_FRAMES BGR frames straight from cv2.VideoCapture
    returns float32 array (1, 3, T, H, W), ready for the model (wrap with torch.from_numpy).
    """
    if len(frames_bgr) != NUM_FRAMES:
        idxs = sample_indices(len(frames_bgr), NUM_FRAMES)
        frames_bgr = [frames_bgr[i] for i in idxs]
    clip = np.stack([resize_rgb(f) for f in frames_bgr])
    clip = center_crop(clip)
    return normalize(clip)[None]
