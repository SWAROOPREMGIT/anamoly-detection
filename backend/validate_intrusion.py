import json
from datetime import datetime, timezone
from pathlib import Path

from backend.config import Config
from backend.services.intrusion_detection_service import analyze_intrusion_video

BASE_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = BASE_DIR / "samples"
RESULTS_DIR = BASE_DIR / "results"

VALIDATION_CLIPS = [
    (SAMPLES_DIR / "sample_normal_patrol.mp4", False, "Synthetic patrol figure outside pose threshold"),
    (SAMPLES_DIR / "validation_50" / "NonFight" / "2lrARl7utL4_1.avi", False, "Person outside default central restricted zone"),
    (SAMPLES_DIR / "validation_50" / "NonFight" / "7gLKFV5voOg_0.avi", False, "No sustained central-zone entry"),
    (SAMPLES_DIR / "validation_50" / "NonFight" / "aZxUVVqk_0.avi", False, "No sustained central-zone entry"),
    (SAMPLES_DIR / "validation_50" / "NonFight" / "1AURh0Wj_0.avi", True, "Person enters default central restricted zone"),
    (SAMPLES_DIR / "validation_50" / "NonFight" / "1W8hsVvyKt4_1.avi", True, "Person enters default central restricted zone"),
    (SAMPLES_DIR / "validation_50" / "NonFight" / "CrBTbDcb_0.avi", True, "Person enters default central restricted zone"),
    (SAMPLES_DIR / "fall_validation" / "Fall" / "Fall" / "Raw_Video" / "20240912_101331.mp4", True, "Person positioned inside default central restricted zone"),
]


def main() -> None:
    print("Intrusion Detection Validation")
    print("=" * 45)
    print(f"Restricted zone: {Config.INTRUSION_ZONE}")

    records = []
    passed = 0

    for video_path, expected, description in VALIDATION_CLIPS:
        if not video_path.is_file():
            raise FileNotFoundError(f"Missing validation clip: {video_path}")

        res = analyze_intrusion_video(str(video_path))
        actual = bool(res["intrusion_detected"])
        ok = actual == expected
        if ok:
            passed += 1

        records.append({
            "filename": video_path.name,
            "description": description,
            "expected_intrusion": expected,
            "actual_intrusion": actual,
            "correct": ok,
            "frames_analyzed": res["frames_analyzed"],
            "events": res["events"],
        })
        print(
            f"{video_path.name} | expected={expected} | actual={actual} | "
            f"frames={res['frames_analyzed']} | events={len(res['events'])} | "
            f"{'PASS' if ok else 'FAIL'}"
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = RESULTS_DIR / "intrusion_validation_results.json"
    notes_path = RESULTS_DIR / "intrusion_validation_notes.txt"

    payload = {
        "dataset": "Local Sample & Validation Clips (8 clips: 4 negative, 4 positive)",
        "protocol": (
            "MediaPipe PoseLandmarker Lite bounding-box centre check against "
            f"INTRUSION_ZONE={list(Config.INTRUSION_ZONE)}"
        ),
        "zone": {
            "x_min": Config.INTRUSION_ZONE[0],
            "y_min": Config.INTRUSION_ZONE[1],
            "x_max": Config.INTRUSION_ZONE[2],
            "y_max": Config.INTRUSION_ZONE[3],
        },
        "total": len(records),
        "passed": passed,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "results": records,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "Intrusion Detection Validation (Positive & Negative)",
        f"Date: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"Zone: {Config.INTRUSION_ZONE}",
        f"Passed: {passed}/{len(records)}",
        "",
    ]
    for r in records:
        lines.append(
            f"- {r['filename']}: expected={r['expected_intrusion']}, "
            f"actual={r['actual_intrusion']}, frames={r['frames_analyzed']}, "
            f"events={len(r['events'])}, result={'PASS' if r['correct'] else 'FAIL'}"
        )
    notes_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\nSummary: {passed}/{len(records)} passed")
    print(f"Saved JSON: {json_path}")
    print(f"Saved Notes: {notes_path}")


if __name__ == "__main__":
    main()
