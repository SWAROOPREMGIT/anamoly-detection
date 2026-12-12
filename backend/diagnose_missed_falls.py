import os
import cv2
import mediapipe as mp
from collections import deque

from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from services.fall_detection_service import (
    MODEL_PATH,
    _analyse_landmarks,
    TORSO_ANGLE_THRESHOLD,
    HIP_MOVEMENT_THRESHOLD,
    MOVEMENT_WINDOW_SECONDS,
)

BASE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "samples", "fall_validation", "Fall"
)

TARGETS = [
    "20240912_101943.mp4",
    "20240912_104404.mp4",
]

options = vision.PoseLandmarkerOptions(
    base_options=python.BaseOptions(model_asset_path=MODEL_PATH),
    running_mode=vision.RunningMode.VIDEO,
    num_poses=1,
    min_pose_detection_confidence=0.5,
    min_pose_presence_confidence=0.5,
    min_tracking_confidence=0.5,
)

for root, _, files in os.walk(BASE):
    for filename in TARGETS:
        if filename not in files:
            continue

        path = os.path.join(root, filename)
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        interval = max(1, round(fps / 10))

        positions = deque()
        candidate = 0
        frame_index = 0

        print("\n\nVIDEO:", filename)
        print("time | angle | hip_y | hip_drop | posture | movement | candidate")

        with vision.PoseLandmarker.create_from_options(options) as landmarker:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break

                if frame_index % interval == 0:
                    timestamp = frame_index / fps
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    image = mp.Image(
                        image_format=mp.ImageFormat.SRGB,
                        data=rgb,
                    )
                    result = landmarker.detect_for_video(
                        image, int(timestamp * 1000)
                    )

                    if result.pose_landmarks:
                        m = _analyse_landmarks(result.pose_landmarks[0])

                        if m is not None:
                            hip_y = m["hip_y"]
                            angle = m["torso_angle"]
                            positions.append((timestamp, hip_y))

                            while positions and timestamp - positions[0][0] > MOVEMENT_WINDOW_SECONDS:
                                positions.popleft()

                            hip_drop = (
                                hip_y - positions[0][1]
                                if len(positions) >= 2 else 0.0
                            )

                            posture = angle >= TORSO_ANGLE_THRESHOLD
                            movement = hip_drop >= HIP_MOVEMENT_THRESHOLD
                            possible = posture or movement
                            candidate = candidate + 1 if possible else 0

                            print(
                                f"{timestamp:4.2f} | {angle:5.1f} | "
                                f"{hip_y:.3f} | {hip_drop:+.3f} | "
                                f"{posture!s:7} | {movement!s:8} | {candidate}"
                            )
                        else:
                            print(f"{timestamp:4.2f} | landmarks unusable")
                    else:
                        print(f"{timestamp:4.2f} | no pose detected")

                frame_index += 1

        cap.release()
