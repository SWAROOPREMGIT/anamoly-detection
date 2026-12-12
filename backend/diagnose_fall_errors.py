import os
from services.fall_detection_service import analyze_fall_video

BASE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "samples",
    "fall_validation",
    "No_Fall"
)

TARGETS = {
    "B_D_0011.mp4",
    "B_D_0012.mp4",
    "B_D_0021.mp4",
    "B_D_0022.mp4",
    "B_D_0023.mp4",
    "B_D_0024.mp4",
    "B_D_0025.mp4",
}

for root, _, files in os.walk(BASE):
    for filename in files:
        if filename in TARGETS:
            path = os.path.join(root, filename)
            result = analyze_fall_video(path)

            print("\nVIDEO:", filename)
            print("EVENTS:", result["events"])
