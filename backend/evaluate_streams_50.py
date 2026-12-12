
"""
Evaluate RGB-only, Optical-Flow-only and multiple
Two-Stream fusion ratios on all 50 validation videos.
"""

import csv
import time
from pathlib import Path

import numpy as np
import torch

from backend.config import Config
from backend.models import two_stream_model
from backend.models.two_stream_model import load_two_stream_models
from backend.services.two_stream_processor import (
    preprocess_rgb_video,
    preprocess_flow_video,
)

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "backend" / "samples" / "validation_50"
RESULTS_DIR = ROOT / "backend" / "results"

CLASSES = ["NonFight", "Fight"]

FUSION_RATIOS = {
    "Fusion 50:50": (0.50, 0.50),
    "Fusion 30:70": (0.30, 0.70),
    "Fusion 20:80": (0.20, 0.80),
}


def calculate_metrics(actual, predicted):
    tn = sum(a == 0 and p == 0 for a, p in zip(actual, predicted))
    fp = sum(a == 0 and p == 1 for a, p in zip(actual, predicted))
    fn = sum(a == 1 and p == 0 for a, p in zip(actual, predicted))
    tp = sum(a == 1 and p == 1 for a, p in zip(actual, predicted))

    total = len(actual)

    accuracy = (tp + tn) / total if total else 0
    precision = tp / (tp + fp) if (tp + fp) else 0
    recall = tp / (tp + fn) if (tp + fn) else 0

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    return {
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
    }


def main():
    videos = []

    for label in CLASSES:
        folder = DATASET / label

        if not folder.is_dir():
            raise FileNotFoundError(f"Missing folder: {folder}")

        for path in sorted(folder.glob("*.avi")):
            videos.append((path, label))

    if len(videos) != 50:
        raise ValueError(f"Expected 50 videos, found {len(videos)}")

    print("Loading Two-Stream models...")
    load_two_stream_models(Config.TWO_STREAM_MODELS_DIR)

    rgb_model = two_stream_model.RGB_MODEL
    flow_model = two_stream_model.FLOW_MODEL

    actual_labels = []
    rgb_predictions = []
    flow_predictions = []

    fusion_predictions = {
        name: [] for name in FUSION_RATIOS
    }

    rows = []
    start = time.time()

    for index, (path, actual_label) in enumerate(videos, start=1):
        actual = CLASSES.index(actual_label)

        try:
            rgb_tensor = preprocess_rgb_video(str(path))
            flow_tensor = preprocess_flow_video(str(path))

            with torch.no_grad():
                rgb_prob = torch.softmax(
                    rgb_model(rgb_tensor), dim=1
                ).mean(dim=0)

                flow_prob = torch.softmax(
                    flow_model(flow_tensor), dim=1
                ).mean(dim=0)

                fusion_probabilities = {
                    name: (
                        rgb_weight * rgb_prob
                        + flow_weight * flow_prob
                    )
                    for name, (rgb_weight, flow_weight)
                    in FUSION_RATIOS.items()
                }

            rgb_values = rgb_prob.cpu().numpy()
            flow_values = flow_prob.cpu().numpy()

            rgb_pred = int(np.argmax(rgb_values))
            flow_pred = int(np.argmax(flow_values))

            actual_labels.append(actual)
            rgb_predictions.append(rgb_pred)
            flow_predictions.append(flow_pred)

            row = {
                "filename": path.name,
                "actual": actual_label,
                "rgb_prediction": CLASSES[rgb_pred],
                "rgb_confidence": round(
                    float(rgb_values[rgb_pred]), 4
                ),
                "flow_prediction": CLASSES[flow_pred],
                "flow_confidence": round(
                    float(flow_values[flow_pred]), 4
                ),
            }

            prediction_summary = []

            for name, probabilities in fusion_probabilities.items():
                values = probabilities.cpu().numpy()
                prediction = int(np.argmax(values))

                fusion_predictions[name].append(prediction)

                row[f"{name.lower().replace(':', '').replace(' ', '_')}_prediction"] = (
                    CLASSES[prediction]
                )
                row[f"{name.lower().replace(':', '').replace(' ', '_')}_confidence"] = (
                    round(float(values[prediction]), 4)
                )

                prediction_summary.append(
                    f"{name}: {CLASSES[prediction]}"
                )

            rows.append(row)

            print(
                f"[{index:02d}/50] {path.name} | "
                f"RGB: {CLASSES[rgb_pred]} | "
                f"Flow: {CLASSES[flow_pred]} | "
                + " | ".join(prediction_summary)
            )

        except Exception as exc:
            print(f"[{index:02d}/50] ERROR: {path.name}: {exc}")

    if len(actual_labels) != 50:
        raise RuntimeError(
            f"Only {len(actual_labels)} videos evaluated successfully. "
            "Metrics will not be calculated on an incomplete dataset."
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    csv_path = RESULTS_DIR / "two_stream_all_streams_50.csv"

    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    methods = {
        "RGB only": calculate_metrics(
            actual_labels, rgb_predictions
        ),
        "Optical Flow only": calculate_metrics(
            actual_labels, flow_predictions
        ),
    }

    for name, predictions in fusion_predictions.items():
        methods[name] = calculate_metrics(
            actual_labels, predictions
        )

    print("\n" + "=" * 70)
    print("FULL 50-VIDEO STREAM AND FUSION COMPARISON")
    print("=" * 70)

    for name, metrics in methods.items():
        print(f"\n{name}")
        print(f"Accuracy:  {metrics['accuracy']:.2%}")
        print(f"Precision: {metrics['precision']:.2%}")
        print(f"Recall:    {metrics['recall']:.2%}")
        print(f"F1-score:  {metrics['f1']:.2%}")
        print(
            "Confusion matrix [[TN, FP], [FN, TP]]: "
            f"[[{metrics['tn']}, {metrics['fp']}], "
            f"[{metrics['fn']}, {metrics['tp']}]]"
        )

    print(f"\nTime taken: {time.time() - start:.2f} seconds")
    print(f"CSV saved: {csv_path}")


if __name__ == "__main__":
    main()
