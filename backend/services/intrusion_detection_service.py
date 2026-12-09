
"""
Experimental intrusion detection using MediaPipe Pose Landmarker.

Estimates a person's bounding box from visible pose landmarks and checks
whether it overlaps a configured restricted zone.
"""

import logging
import os

import cv2
import mediapipe as mp

from mediapipe.tasks.python import vision
from mediapipe.tasks.python.core.base_options import BaseOptions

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


def analyze_intrusion_video(video_path: str) -> dict:
    """
    Analyze a video for possible entry into a configured restricted zone.

    This is an experimental single-person pose-based prototype.
    """

    if not os.path.isfile(MODEL_PATH):
        raise FileNotFoundError(
            f"Pose model not found: {MODEL_PATH}"
        )

    zone = Config.INTRUSION_ZONE
    x_min, y_min, x_max, y_max = zone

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

    fps = capture.get(cv2.CAP_PROP_FPS)
    if not fps or fps <= 0:
        fps = 30.0

    frame_interval = max(1, int(fps / SAMPLE_FPS))

    frames_analyzed = 0
    consecutive_inside = 0
    intrusion_active = False
    events = []
    frame_index = 0

    try:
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
                    frame, cv2.COLOR_BGR2RGB
                )

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb_frame
                )

                timestamp_ms = int(
                    current_index * 1000 / fps
                )

                result = landmarker.detect_for_video(
                    mp_image, timestamp_ms
                )

                person_inside = False

                if result.pose_landmarks:
                    landmarks = result.pose_landmarks[0]

                    visible_points = [
                        landmark
                        for landmark in landmarks
                        if landmark.visibility
                        >= LANDMARK_VISIBILITY_THRESHOLD
                    ]

                    if len(visible_points) >= 5:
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

                        # Check whether the estimated person box
                        # overlaps the restricted zone.
                        person_inside = (
                            person_x_max >= x_min
                            and person_x_min <= x_max
                            and person_y_max >= y_min
                            and person_y_min <= y_max
                        )

                if person_inside:
                    consecutive_inside += 1

                    if (
                        consecutive_inside >= PERSISTENCE_FRAMES
                        and not intrusion_active
                    ):
                        intrusion_active = True

                        events.append({
                            "event": "Possible intrusion",
                            "timestamp_seconds": round(
                                current_index / fps, 2
                            ),
                            "zone": {
                                "x_min": x_min,
                                "y_min": y_min,
                                "x_max": x_max,
                                "y_max": y_max,
                            }
                        })

                else:
                    consecutive_inside = 0
                    intrusion_active = False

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
        "method": "Pose-landmark bounding-box zone overlap",
        "experimental": True,
    }
