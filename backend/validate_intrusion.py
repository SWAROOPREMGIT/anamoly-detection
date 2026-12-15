from pathlib import Path
from backend.services.intrusion_detection_service import analyze_intrusion_video

BASE_DIR = Path(__file__).resolve().parent
video = BASE_DIR / "samples" / "sample_normal_patrol.mp4"

result = analyze_intrusion_video(str(video))

print("Intrusion validation")
print("Video:", video.name)
print("Expected intrusion:", False)
print("Actual intrusion:", result["intrusion_detected"])
print("Frames analyzed:", result["frames_analyzed"])
print("Events:", len(result["events"]))
print("Result:", "PASS" if not result["intrusion_detected"] else "FAIL")
