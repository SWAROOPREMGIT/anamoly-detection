
"""
Preprocessing utilities for the Two-Stream PyTorch model.

Matches the temporal sampling and optical-flow preprocessing
used during Kaggle training.
"""

import cv2
import numpy as np
import torch

if __package__ and __package__.startswith("backend."):
    from ..models import two_stream_model
else:
    import models.two_stream_model as two_stream_model


def _read_video_segments(video_path):
    """
    Read the complete video and create 3 temporal segments.
    Each segment contains 6 consecutive frames.
    """

    if two_stream_model.MODEL_CONFIG is None:
        raise RuntimeError("Two-stream models must be loaded first.")

    image_size = two_stream_model.MODEL_CONFIG["image_size"]

    cap = cv2.VideoCapture(video_path)

    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")

    frames = []

    while True:
        success, frame = cap.read()

        if not success:
            break

        frame = cv2.resize(frame, (image_size, image_size))
        frames.append(frame)

    cap.release()

    # Match the minimum-length check used during training.
    if len(frames) < 7:
        raise ValueError("Video must contain at least 7 frames.")

    # Match Kaggle training: L=5, K=3.
    starts = np.linspace(
        0,
        len(frames) - 6,
        3
    ).astype(int)

    segments = []

    for start in starts:
        segment = frames[start:start + 6]

        if len(segment) != 6:
            continue

        segments.append(segment)

    if len(segments) != 3:
        raise ValueError("Could not create 3 valid video segments.")

    return segments


def preprocess_rgb_video(video_path):
    """
    Prepare 3 RGB samples.
    Uses the third frame of each 6-frame segment,
    matching Kaggle training.
    """

    segments = _read_video_segments(video_path)

    rgb_samples = []

    for segment in segments:
        frame = segment[2]

        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frame = frame.astype(np.float32) / 255.0

        frame = np.transpose(frame, (2, 0, 1))

        rgb_samples.append(frame)

    rgb_array = np.stack(rgb_samples, axis=0)

    rgb_tensor = torch.from_numpy(rgb_array)

    return rgb_tensor.to(two_stream_model.DEVICE)


def preprocess_flow_video(video_path):
    """
    Prepare 3 optical-flow samples.
    Each sample contains 10 channels from 5 consecutive
    Farneback optical-flow pairs.
    """

    if two_stream_model.MODEL_CONFIG is None:
        raise RuntimeError("Two-stream models must be loaded first.")

    flow_channels = two_stream_model.MODEL_CONFIG["flow_channels"]

    if flow_channels != 10:
        raise ValueError("This processor expects 10 Flow channels.")

    segments = _read_video_segments(video_path)

    flow_samples = []

    for segment in segments:

        gray_frames = [
            cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            for frame in segment
        ]

        channels = []

        for i in range(5):

            flow = cv2.calcOpticalFlowFarneback(
                gray_frames[i],
                gray_frames[i + 1],
                None,
                0.5, 3, 15, 3, 5, 1.2, 0
            )

            flow_x = np.clip(flow[:, :, 0], -20, 20) / 20.0
            flow_y = np.clip(flow[:, :, 1], -20, 20) / 20.0

            channels.append(flow_x)
            channels.append(flow_y)

        flow_array = np.stack(
            channels,
            axis=0
        ).astype(np.float32)

        flow_samples.append(flow_array)

    flow_batch = np.stack(flow_samples, axis=0)

    flow_tensor = torch.from_numpy(flow_batch)

    return flow_tensor.to(two_stream_model.DEVICE)
