"""Generate plots of measured history and compare recorded experiments."""

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import MaxNLocator

from .r3d_checkpoint import atomic_target
from .r3d_data import RWF_SOURCE, SMOKE_SOURCE


def plot_history(history: list[dict], source: str, path: Path) -> None:
    epochs = [row["epoch"] for row in history]
    figure, axes = plt.subplots(2, 2, figsize=(9, 6), layout="constrained")
    title = "Synthetic smoke test" if source == SMOKE_SOURCE else "RWF-2000 validation"
    figure.suptitle(f"R3D-18 · {title}", fontsize=15)
    for axis, metric, label in zip(axes[0], ("loss", "accuracy"), ("Cross-entropy loss", "Accuracy")):
        axis.plot(epochs, [row["train"][metric] for row in history], "o-", color="#127570", label="Train")
        axis.plot(epochs, [row["validation"][metric] for row in history], "s--", color="#9E4340",
                  markerfacecolor="none", label="Validation")
        axis.set_ylabel(label)
        axis.legend()
    axes[0, 1].set_ylim(-0.02, 1.02)
    axes[1, 0].plot(epochs, [row["validation"]["f1"] for row in history], "s-", color="#9E4340")
    axes[1, 0].set_ylabel("Validation Fight F1")
    axes[1, 0].set_ylim(-0.02, 1.02)
    axes[1, 1].plot(epochs, [row["learning_rate"] for row in history], "o-", color="#455883")
    axes[1, 1].set_ylabel("Learning rate")
    axes[1, 1].set_yscale("log")
    for axis in axes.flat:
        axis.set_xlabel("Epoch")
        axis.xaxis.set_major_locator(MaxNLocator(integer=True))
        axis.grid(axis="y", alpha=0.22)
    try:
        with atomic_target(path) as temporary:
            figure.savefig(temporary, dpi=170, format="png")
    finally:
        plt.close(figure)


def comparison_table(root: Path, out: Path, source: str = RWF_SOURCE) -> int:
    rows = []
    for path in sorted(root.rglob("experiment.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        if run["source"] != source:
            continue
        best = run["best_metrics"]
        rows.append({
            "run": path.parent.relative_to(root).as_posix(), "run_id": run["run_id"], "source": source,
            "validation_sha256": run["dataset_audit"]["val"].get("sha256", ""),
            "seed": run["config"]["seed"], "device_at_best_epoch": best["environment"]["device"],
            "hardware": json.dumps(best["environment"], sort_keys=True),
            "training_seconds": run["training_seconds"], "status": run["status"],
            "epochs_completed": run["epochs_completed"], "best_epoch": best["epoch"],
            **best["validation"], "checkpoint": str(path.parent / run["best_checkpoint"]),
            "configuration": json.dumps(run["config"], sort_keys=True),
        })
    if not rows:
        raise ValueError(f"No {source} experiments under {root}")
    with atomic_target(out) as temporary, temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/r3d18"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/r3d18/comparison.csv"))
    parser.add_argument("--source", choices=(RWF_SOURCE, SMOKE_SOURCE), default=RWF_SOURCE)
    args = parser.parse_args()
    try:
        count = comparison_table(args.root, args.out, args.source)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Comparison failed: {exc}\n")
    print(f"Wrote {count} {args.source} experiments to {args.out}")


if __name__ == "__main__":
    main()
