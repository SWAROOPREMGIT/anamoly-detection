
import csv
from pathlib import Path

RESULTS = (
    Path(__file__).resolve().parent
    / "results"
    / "two_stream_all_streams_50.csv"
)

def fight_probability(prediction, confidence):
    confidence = float(confidence)

    if prediction == "Fight":
        return confidence

    return 1.0 - confidence


def calculate_metrics(actual, predicted):
    tn = sum(a == 0 and p == 0 for a, p in zip(actual, predicted))
    fp = sum(a == 0 and p == 1 for a, p in zip(actual, predicted))
    fn = sum(a == 1 and p == 0 for a, p in zip(actual, predicted))
    tp = sum(a == 1 and p == 1 for a, p in zip(actual, predicted))

    accuracy = (tn + tp) / len(actual)
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    return accuracy, precision, recall, f1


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
            fight_probability(
                row["rgb_prediction"],
                row["rgb_confidence"]
            )
        )

        flow_probs.append(
            fight_probability(
                row["flow_prediction"],
                row["flow_confidence"]
            )
        )

    results = []

    print("\nOFFLINE FUSION WEIGHT EXPERIMENT")
    print("=" * 75)
    print("RGB weight | Flow weight | Accuracy | Precision | Recall | F1")
    print("-" * 75)

    for step in range(21):
        rgb_weight = step * 0.05
        flow_weight = 1.0 - rgb_weight

        predictions = []

        for rgb, flow in zip(rgb_probs, flow_probs):
            fused_fight_probability = (
                rgb_weight * rgb + flow_weight * flow
            )

            predictions.append(
                1 if fused_fight_probability > 0.5 else 0
            )

        accuracy, precision, recall, f1 = calculate_metrics(
            actual, predictions
        )

        results.append({
            "rgb_weight": rgb_weight,
            "flow_weight": flow_weight,
            "accuracy": accuracy,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        })

        print(
            f"{rgb_weight:10.2f} | {flow_weight:11.2f} | "
            f"{accuracy:8.2%} | {precision:9.2%} | "
            f"{recall:6.2%} | {f1:6.2%}"
        )

    best = max(results, key=lambda result: result["accuracy"])

    print("\nBest accuracy on this validation set:")
    print(f"RGB weight:  {best['rgb_weight']:.2f}")
    print(f"Flow weight: {best['flow_weight']:.2f}")
    print(f"Accuracy:    {best['accuracy']:.2%}")
    print(f"Precision:   {best['precision']:.2%}")
    print(f"Recall:      {best['recall']:.2%}")
    print(f"F1-score:    {best['f1']:.2%}")

    output = RESULTS.parent / "fusion_weight_experiment_50.csv"

    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)

    print(f"\nExperiment results saved to: {output}")


if __name__ == "__main__":
    main()
