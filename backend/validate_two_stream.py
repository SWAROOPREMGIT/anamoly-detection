
"""
Evaluate the Two-Stream RGB + Optical Flow model
on the balanced 50-video validation dataset.

Expected structure:
backend/samples/validation_50/
    Fight/
    NonFight/
"""

import csv
import time
from pathlib import Path

import numpy as np

from backend.config import Config
from backend.models import two_stream_model
from backend.models.two_stream_model import (
    load_two_stream_models,
    predict_two_stream,
)
from backend.services.two_stream_processor import (
    preprocess_rgb_video,
    preprocess_flow_video,
)


ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = ROOT / "backend" / "samples" / "validation_50"
RESULTS_DIR = ROOT / "backend" / "results"

CLASSES = ["NonFight", "Fight"]


def main():
    print("\nTwo-Stream 50-Video Validation")
    print("=" * 45)

    # Verify dataset
    if not (DATASET_DIR / "Fight").is_dir():
        raise FileNotFoundError("Fight folder not found.")

    if not (DATASET_DIR / "NonFight").is_dir():
        raise FileNotFoundError("NonFight folder not found.")

    videos = []

    for label in CLASSES:
        folder = DATASET_DIR / label

        for path in sorted(folder.glob("*.avi")):
            videos.append((path, label))

    if len(videos) != 50:
        raise ValueError(
            f"Expected 50 videos, found {len(videos)}."
        )

    print(f"Videos found: {len(videos)}")
    print("Loading Two-Stream models...")

    load_info = load_two_stream_models(
        Config.TWO_STREAM_MODELS_DIR
    )

    print(f"Models loaded: {load_info}")

    if two_stream_model.MODEL_CONFIG["classes"] != CLASSES:
        raise ValueError(
            "Model class order does not match validation labels."
        )

    results = []
    correct = 0
    failed = 0
    start_time = time.time()

    for index, (video_path, actual_label) in enumerate(
        videos, start=1
    ):
        try:
            rgb_tensor = preprocess_rgb_video(
                str(video_path)
            )

            flow_tensor = preprocess_flow_video(
                str(video_path)
            )

            probabilities = predict_two_stream(
                rgb_tensor,
                flow_tensor
            )

            # Match production inference:
            # average the 3 segment predictions.
            probabilities = (
                probabilities.mean(dim=0)
                .cpu()
                .numpy()
            )

            predicted_label = CLASSES[
                int(np.argmax(probabilities))
            ]

            confidence = float(
                probabilities.max()
            )

            is_correct = predicted_label == actual_label

            if is_correct:
                correct += 1

            results.append({
                "filename": video_path.name,
                "actual": actual_label,
                "predicted": predicted_label,
                "confidence": round(confidence, 4),
                "nonfight_probability": round(
                    float(probabilities[0]), 4
                ),
                "fight_probability": round(
                    float(probabilities[1]), 4
                ),
                "correct": is_correct,
                "error": "",
            })

            status = "CORRECT" if is_correct else "WRONG"

            print(
                f"[{index:02d}/50] {status} | "
                f"Actual: {actual_label} | "
                f"Predicted: {predicted_label} | "
                f"Confidence: {confidence:.2%} | "
                f"{video_path.name}"
            )

        except Exception as exc:
            failed += 1

            results.append({
                "filename": video_path.name,
                "actual": actual_label,
                "predicted": "ERROR",
                "confidence": "",
                "nonfight_probability": "",
                "fight_probability": "",
                "correct": False,
                "error": str(exc),
            })

            print(
                f"[{index:02d}/50] ERROR | "
                f"{video_path.name}: {exc}"
            )

    # Calculate metrics using successfully processed videos.
    evaluated = len(results) - failed

    tp = sum(
        r["actual"] == "Fight"
        and r["predicted"] == "Fight"
        for r in results
    )

    tn = sum(
        r["actual"] == "NonFight"
        and r["predicted"] == "NonFight"
        for r in results
    )

    fp = sum(
        r["actual"] == "NonFight"
        and r["predicted"] == "Fight"
        for r in results
    )

    fn = sum(
        r["actual"] == "Fight"
        and r["predicted"] == "NonFight"
        for r in results
    )

    accuracy = correct / evaluated if evaluated else 0
    precision = tp / (tp + fp) if (tp + fp) else 0
    recall = tp / (tp + fn) if (tp + fn) else 0

    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall)
        else 0
    )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    csv_path = RESULTS_DIR / "two_stream_validation_50.csv"

    with csv_path.open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=results[0].keys()
        )
        writer.writeheader()
        writer.writerows(results)

    elapsed = time.time() - start_time

    print("\n" + "=" * 45)
    print("VALIDATION SUMMARY")
    print("=" * 45)

    print(f"Total videos:       {len(videos)}")
    print(f"Successfully run:   {evaluated}")
    print(f"Failed videos:      {failed}")
    print(f"Correct:            {correct}")
    print(f"Incorrect:          {evaluated - correct}")
    print(f"Accuracy:           {accuracy:.2%}")
    print(f"Precision (Fight):  {precision:.2%}")
    print(f"Recall (Fight):     {recall:.2%}")
    print(f"F1-score (Fight):   {f1:.2%}")

    print("\nConfusion Matrix")
    print("                  Predicted")
    print("                  NonFight  Fight")
    print(f"Actual NonFight   {tn:8d}  {fp:5d}")
    print(f"Actual Fight      {fn:8d}  {tp:5d}")

    print("\nMisclassified Videos")

    for result in results:
        if not result["correct"]:
            print(
                f"{result['filename']} | "
                f"Actual: {result['actual']} | "
                f"Predicted: {result['predicted']}"
            )

    print(f"\nTime taken: {elapsed:.2f} seconds")
    print(f"CSV saved: {csv_path}")


if __name__ == "__main__":
    main()
