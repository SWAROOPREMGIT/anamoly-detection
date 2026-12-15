
"""
Experimental fall detection using MediaPipe PoseLandmarker.

Uses temporal body-landmark changes and posture persistence.
This is a rule-based prototype, not a validated safety system.
"""

import logging
import os
import math
from collections import deque

import cv2
import mediapipe as mp

from mediapipe.tasks import python
from mediapipe.tasks.python import vision

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

logger = logging.getLogger(__name__)

MODEL_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "models",
    "pose_landmarker_lite.task",
)

LEFT_SHOULDER = 11
RIGHT_SHOULDER = 12
LEFT_HIP = 23
RIGHT_HIP = 24

# Experimental parameters. These require broader validation.
TORSO_ANGLE_THRESHOLD = 55.0
HIP_MOVEMENT_THRESHOLD = 0.08
PERSISTENCE_FRAMES = 3
MOVEMENT_WINDOW_SECONDS = 1.5


def _midpoint(a, b):
    return ((a.x + b.x) / 2, (a.y + b.y) / 2)


def _analyse_landmarks(landmarks):
    """Calculate torso angle and normalized hip position."""

    required = [
        LEFT_SHOULDER,
        RIGHT_SHOULDER,
        LEFT_HIP,
        RIGHT_HIP,
    ]

    if len(landmarks) <= max(required):
        return None

    selected = [landmarks[index] for index in required]

    if any(
        getattr(point, "visibility", 1.0) < 0.4
        for point in selected
    ):
        return None

    shoulder_x, shoulder_y = _midpoint(
        landmarks[LEFT_SHOULDER],
        landmarks[RIGHT_SHOULDER],
    )

    hip_x, hip_y = _midpoint(
        landmarks[LEFT_HIP],
        landmarks[RIGHT_HIP],
    )

    dx = hip_x - shoulder_x
    dy = hip_y - shoulder_y

    angle = math.degrees(
        math.atan2(abs(dx), abs(dy) + 1e-6)
    )

    return {
        "torso_angle": angle,
        "hip_y": hip_y,
    }


def analyze_fall_video(video_path):
    """Analyse a video and return an experimental fall assessment."""

    if not os.path.isfile(MODEL_PATH):
        raise FileNotFoundError(
            f"PoseLandmarker model not found: {MODEL_PATH}"
        )

    if not os.path.isfile(video_path):
        raise FileNotFoundError(
            f"Video not found: {video_path}"
        )

    cap = cv2.VideoCapture(video_path)

    if not cap.isOpened():
        raise ValueError("Unable to open video.")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)

        if not math.isfinite(fps) or fps <= 0:
            fps = 30.0

        sample_interval = max(1, round(fps / 10))
        torso_threshold = getattr(Config, "FALL_TORSO_ANGLE_THRESHOLD", TORSO_ANGLE_THRESHOLD)
        hip_threshold = getattr(Config, "FALL_HIP_MOVEMENT_THRESHOLD", HIP_MOVEMENT_THRESHOLD)
        pose_confidence = getattr(Config, "FALL_POSE_CONFIDENCE", 0.5)
        persistence_target = max(1, int(getattr(Config, "FALL_PERSISTENCE_FRAMES", PERSISTENCE_FRAMES)))

        options = vision.PoseLandmarkerOptions(
            base_options=python.BaseOptions(
                model_asset_path=MODEL_PATH
            ),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=pose_confidence,
            min_pose_presence_confidence=pose_confidence,
            min_tracking_confidence=0.5,
        )

        frames_analyzed = 0
        fall_detected = False
        events = []

        recent_positions = deque()
        candidate_frames = 0
        candidate_start_time = None
        last_timestamp_ms = -1

        with vision.PoseLandmarker.create_from_options(
            options
        ) as landmarker:

            frame_index = 0

            while True:
                success, frame = cap.read()

                if not success:
                    break

                if frame_index % sample_interval != 0:
                    frame_index += 1
                    continue

                current_time = frame_index / fps
                timestamp_ms = int(current_time * 1000)
                if timestamp_ms <= last_timestamp_ms:
                    timestamp_ms = last_timestamp_ms + 1
                last_timestamp_ms = timestamp_ms

                rgb_frame = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB,
                )

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb_frame,
                )

                result = landmarker.detect_for_video(
                    mp_image,
                    timestamp_ms,
                )

                frames_analyzed += 1

                if result.pose_landmarks:
                    measurements = _analyse_landmarks(
                        result.pose_landmarks[0]
                    )

                    if measurements is not None:
                        hip_y = measurements["hip_y"]
                        angle = measurements["torso_angle"]

                        recent_positions.append(
                            (current_time, hip_y)
                        )

                        while (
                            recent_positions
                            and current_time - recent_positions[0][0]
                            > MOVEMENT_WINDOW_SECONDS
                        ):
                            recent_positions.popleft()

                        hip_drop = 0.0

                        if len(recent_positions) >= 2:
                            hip_drop = (
                                hip_y - recent_positions[0][1]
                            )

                        sudden_movement = (
                            hip_drop >= hip_threshold
                        )

                        horizontal_posture = (
                            angle >= torso_threshold
                        )

                        possible_fall = (
                            sudden_movement or horizontal_posture
                        )

                        if possible_fall:
                            if candidate_frames == 0:
                                candidate_start_time = current_time

                            candidate_frames += 1
                        else:
                            candidate_frames = 0
                            candidate_start_time = None

                        if (
                            candidate_frames >= persistence_target
                            and not fall_detected
                        ):
                            fall_detected = True

                            events.append({
                                "timestamp_seconds": round(
                                    candidate_start_time
                                    if candidate_start_time is not None
                                    else current_time,
                                    2,
                                ),
                                "torso_angle": round(angle, 2),
                                "hip_position": round(hip_y, 3),
                                "hip_drop": round(hip_drop, 3),
                            })

                frame_index += 1

        if frames_analyzed == 0:
            raise ValueError("Video contains no readable frames.")

    finally:
        cap.release()

    return {
        "fall_detected": fall_detected,
        "frames_analyzed": frames_analyzed,
        "events": events,
        "model": "MediaPipe PoseLandmarker Lite",
        "method": "Experimental temporal movement and posture analysis",
        "experimental": True,
    }
