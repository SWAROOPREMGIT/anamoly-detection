
"""
Experimental intrusion detection using MediaPipe Pose Landmarker.

Estimates a person's bounding box from visible pose landmarks and checks
whether the person's bounding-box centre enters a configured restricted zone.
"""

import logging
import math
import os

import cv2
import mediapipe as mp

from mediapipe.tasks.python import vision
from mediapipe.tasks.python.core.base_options import BaseOptions

if __package__ and __package__.startswith("backend."):
    from ..config import Config
else:
    from config import Config

logger = logging.getLogger(__name__)

MODEL_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "models",
    "pose_landmarker_lite.task"
)

SAMPLE_FPS = 5
LANDMARK_VISIBILITY_THRESHOLD = 0.5
PERSISTENCE_FRAMES = 2
ENTRY_MARGIN = 0.03

# Require 3 seconds of confirmed outside detections before ending an event.
OUTSIDE_RESET_FRAMES = 15

# Allow brief pose-detection failures.
MISSING_RESET_FRAMES = 5


def analyze_intrusion_video(video_path: str) -> dict:
    """
    Analyze a video for possible entry into a configured restricted zone.

    This is an experimental single-person pose-based prototype.
    """

    if not os.path.isfile(MODEL_PATH):
        raise FileNotFoundError(
            f"Pose model not found: {MODEL_PATH}"
        )

    if not os.path.isfile(video_path):
        raise FileNotFoundError(
            f"Video not found: {video_path}"
        )

    x_min, y_min, x_max, y_max = Config.INTRUSION_ZONE
    if not (0.0 <= x_min < x_max <= 1.0 and 0.0 <= y_min < y_max <= 1.0):
        raise ValueError(
            f"Invalid INTRUSION_ZONE coordinates: {Config.INTRUSION_ZONE}. Expected normalized [0, 1] box."
        )

    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(
            model_asset_path=MODEL_PATH
        ),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=(
            Config.INTRUSION_POSE_CONFIDENCE
        ),
        min_tracking_confidence=0.5,
    )

    capture = cv2.VideoCapture(video_path)

    if not capture.isOpened():
        raise ValueError("Could not open the uploaded video.")

    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)

        if not math.isfinite(fps) or fps <= 0:
            fps = 30.0

        frame_interval = max(1, int(fps / SAMPLE_FPS))

        frames_analyzed = 0
        consecutive_inside = 0
        consecutive_outside = 0
        consecutive_missing = 0

        intrusion_active = False
        events = []
        frame_index = 0
        last_timestamp_ms = -1

        with vision.PoseLandmarker.create_from_options(
            options
        ) as landmarker:

            while True:
                success, frame = capture.read()

                if not success:
                    break

                current_index = frame_index
                frame_index += 1

                if current_index % frame_interval != 0:
                    continue

                frames_analyzed += 1

                rgb_frame = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB
                )

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb_frame
                )

                timestamp_ms = int(
                    current_index * 1000 / fps
                )
                if timestamp_ms <= last_timestamp_ms:
                    timestamp_ms = last_timestamp_ms + 1
                last_timestamp_ms = timestamp_ms

                result = landmarker.detect_for_video(
                    mp_image,
                    timestamp_ms
                )

                person_detected = False
                person_inside = False
                person_box = None

                if result.pose_landmarks:
                    landmarks = result.pose_landmarks[0]

                    visible_points = [
                        landmark
                        for landmark in landmarks
                        if landmark.visibility
                        >= LANDMARK_VISIBILITY_THRESHOLD
                    ]

                    if len(visible_points) >= 5:
                        person_detected = True

                        person_x_min = min(
                            point.x for point in visible_points
                        )
                        person_y_min = min(
                            point.y for point in visible_points
                        )
                        person_x_max = max(
                            point.x for point in visible_points
                        )
                        person_y_max = max(
                            point.y for point in visible_points
                        )

                        person_box = (
                            round(person_x_min, 3),
                            round(person_y_min, 3),
                            round(person_x_max, 3),
                            round(person_y_max, 3),
                        )

                        person_center_x = (
                            person_x_min + person_x_max
                        ) / 2

                        person_center_y = (
                            person_y_min + person_y_max
                        ) / 2
                        person_inside = (
                            (x_min + ENTRY_MARGIN)
                            <= person_center_x <= x_max
                            and y_min <= person_center_y <= y_max
                            )
                if person_inside:
                    consecutive_inside += 1
                    consecutive_outside = 0
                    consecutive_missing = 0

                    if (
                        consecutive_inside >= PERSISTENCE_FRAMES
                        and not intrusion_active
                    ):
                        intrusion_active = True

                        event_timestamp = round(
                            current_index / fps,
                            2
                        )

                        events.append({
                            "event": "Possible intrusion",
                            "timestamp_seconds": event_timestamp,
                            "zone": {
                                "x_min": x_min,
                                "y_min": y_min,
                                "x_max": x_max,
                                "y_max": y_max,
                            }
                        })

                        logger.info(
                            "Intrusion started at %.2f seconds",
                            event_timestamp
                        )

                elif person_detected:
                    consecutive_inside = 0
                    consecutive_missing = 0

                    if intrusion_active:
                        consecutive_outside += 1

                        if (
                            consecutive_outside
                            >= OUTSIDE_RESET_FRAMES
                        ):
                            intrusion_active = False
                            consecutive_outside = 0

                            logger.info(
                                "Intrusion ended at %.2f seconds",
                                current_index / fps
                            )
                    else:
                        consecutive_outside = 0

                else:
                    consecutive_inside = 0
                    consecutive_outside = 0
                    consecutive_missing += 1

                    if (
                        intrusion_active
                        and consecutive_missing >= MISSING_RESET_FRAMES
                    ):
                        intrusion_active = False
                        consecutive_missing = 0

                        logger.info(
                            "Intrusion reset after missing pose detections "
                            "at %.2f seconds",
                            current_index / fps
                        )

                logger.debug(
                    "Intrusion frame %.2fs | detected=%s | "
                    "inside=%s | bbox=%s | active=%s | "
                    "outside_count=%d | missing_count=%d",
                    current_index / fps,
                    person_detected,
                    person_inside,
                    person_box,
                    intrusion_active,
                    consecutive_outside,
                    consecutive_missing,
                )

        if frames_analyzed == 0:
            raise ValueError("Video contains no readable frames.")

    finally:
        capture.release()

    return {
        "intrusion_detected": len(events) > 0,
        "frames_analyzed": frames_analyzed,
        "events": events,
        "restricted_zone": {
            "x_min": x_min,
            "y_min": y_min,
            "x_max": x_max,
            "y_max": y_max,
        },
        "model": "MediaPipe PoseLandmarker Lite",
        "method": "Pose-landmark bounding-box centre zone detection",
        "experimental": True,
    }
