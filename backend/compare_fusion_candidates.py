
import csv
from pathlib import Path

RESULTS = (
    Path(__file__).resolve().parent
    / "results"
    / "two_stream_all_streams_50.csv"
)

CONFIGS = {
    "Original_50_50": (0.50, 0.50),
    "Candidate_A_15_85": (0.15, 0.85),
    "Candidate_B_30_70": (0.30, 0.70),
}


def fight_probability(prediction, confidence):
    confidence = float(confidence)
    return confidence if prediction == "Fight" else 1.0 - confidence


def metrics(actual, predicted):
    tn = sum(a == 0 and p == 0 for a, p in zip(actual, predicted))
    fp = sum(a == 0 and p == 1 for a, p in zip(actual, predicted))
    fn = sum(a == 1 and p == 0 for a, p in zip(actual, predicted))
    tp = sum(a == 1 and p == 1 for a, p in zip(actual, predicted))

    total = len(actual)
    accuracy = (tn + tp) / total
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0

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
    with RESULTS.open("r", newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    if len(rows) != 50:
        raise ValueError(f"Expected 50 rows, found {len(rows)}")

    actual = []
    rgb_probs = []
    flow_probs = []

    for row in rows:
        actual.append(1 if row["actual"] == "Fight" else 0)
        rgb_probs.append(
            fight_probability(row["rgb_prediction"], row["rgb_confidence"])
        )
        flow_probs.append(
            fight_probability(row["flow_prediction"], row["flow_confidence"])
        )

    predictions_by_config = {}

    print("\nCANDIDATE COMPARISON")
    print("=" * 75)

    for name, (rgb_weight, flow_weight) in CONFIGS.items():
        predictions = []

        for rgb, flow in zip(rgb_probs, flow_probs):
            probability = rgb_weight * rgb + flow_weight * flow
            predictions.append(1 if probability > 0.5 else 0)

        predictions_by_config[name] = predictions
        result = metrics(actual, predictions)

        print(f"\n{name} ({rgb_weight:.2f} RGB / {flow_weight:.2f} Flow)")
        print(f"Accuracy:  {result['accuracy']:.2%}")
        print(f"Precision: {result['precision']:.2%}")
        print(f"Recall:    {result['recall']:.2%}")
        print(f"F1-score:  {result['f1']:.2%}")
        print(
            f"Confusion matrix: "
            f"[[{result['tn']}, {result['fp']}], "
            f"[{result['fn']}, {result['tp']}]]"
        )

    print("\nVIDEOS WITH CHANGED PREDICTIONS")
    print("=" * 75)

    original = predictions_by_config["Original_50_50"]

    for index, row in enumerate(rows):
        candidate_a = predictions_by_config["Candidate_A_15_85"][index]
        candidate_b = predictions_by_config["Candidate_B_30_70"][index]

        if candidate_a != original[index] or candidate_b != original[index]:
            print(
                f"{row['filename']} | Actual: {row['actual']} | "
                f"Original: {'Fight' if original[index] else 'NonFight'} | "
                f"A: {'Fight' if candidate_a else 'NonFight'} | "
                f"B: {'Fight' if candidate_b else 'NonFight'}"
            )


if __name__ == "__main__":
    main()
