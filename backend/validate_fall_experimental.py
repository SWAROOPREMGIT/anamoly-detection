
import os
import csv
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    classification_report,
)

from services.fall_detection_experimental import analyze_fall_video

BASE_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "samples",
    "fall_validation",
)

CLASSES = ["Fall", "No_Fall"]

# Evaluate only the selected 25 videos from each class.
SELECTED_FILES = {
    "Fall": None,  # All 25 Fall videos
    "No_Fall": {
        f"B_D_{number:04d}.mp4" for number in range(1, 6)
    } | {
        f"B_D_{number:04d}.mp4" for number in range(11, 26)
    } | {
        f"B_D_{number:04d}_resized.mp4" for number in range(6, 11)
    },
}

results = []
y_true = []
y_pred = []

print("=" * 65)
print("FALL DETECTION VALIDATION - 50 VIDEOS")
print("=" * 65)

for actual_class in CLASSES:
    class_dir = os.path.join(BASE_DIR, actual_class)

    for root, _, files in os.walk(class_dir):
        for filename in sorted(files):
            if not filename.lower().endswith((".mp4", ".avi", ".mov")):
                continue

            if SELECTED_FILES[actual_class] is not None:
                if filename not in SELECTED_FILES[actual_class]:
                    continue

            video_path = os.path.join(root, filename)

            print(f"\nTesting: {actual_class}/{filename}")

            try:
                result = analyze_fall_video(video_path)

                predicted_class = (
                    "Fall" if result["fall_detected"] else "No_Fall"
                )

                y_true.append(actual_class)
                y_pred.append(predicted_class)

                results.append({
                    "filename": filename,
                    "actual": actual_class,
                    "predicted": predicted_class,
                    "correct": actual_class == predicted_class,
                    "frames_analyzed": result["frames_analyzed"],
                    "fall_detected": result["fall_detected"],
                })

                print(f"Actual:    {actual_class}")
                print(f"Predicted: {predicted_class}")
                print(f"Correct:   {actual_class == predicted_class}")

            except Exception as error:
                print(f"ERROR: {error}")

if not y_true:
    raise RuntimeError("No videos were successfully evaluated.")

print("\n" + "=" * 65)
print("VALIDATION SUMMARY")
print("=" * 65)

print(f"Videos evaluated: {len(y_true)}")
print(f"Correct:          {sum(a == b for a, b in zip(y_true, y_pred))}")
print(f"Incorrect:        {sum(a != b for a, b in zip(y_true, y_pred))}")

print(f"\nAccuracy:  {accuracy_score(y_true, y_pred) * 100:.2f}%")
print(
    f"Precision: {precision_score(y_true, y_pred, pos_label='Fall', zero_division=0) * 100:.2f}%"
)
print(
    f"Recall:    {recall_score(y_true, y_pred, pos_label='Fall', zero_division=0) * 100:.2f}%"
)
print(
    f"F1-score:  {f1_score(y_true, y_pred, pos_label='Fall', zero_division=0) * 100:.2f}%"
)

print("\nConfusion Matrix (Fall, No_Fall):")
print(confusion_matrix(y_true, y_pred, labels=CLASSES))

print("\nClassification Report:")
print(classification_report(y_true, y_pred, labels=CLASSES, zero_division=0))

csv_path = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "results",
    "fall_validation_50_experimental.csv",
)

os.makedirs(os.path.dirname(csv_path), exist_ok=True)

with open(csv_path, "w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(file, fieldnames=results[0].keys())
    writer.writeheader()
    writer.writerows(results)

print(f"\nCSV saved to: {csv_path}")
