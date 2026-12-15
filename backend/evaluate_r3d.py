"""Evaluate a checkpoint on its recorded validation split and export predictions."""

import argparse
import csv
import logging
from pathlib import Path

import torch
from tqdm import tqdm

from .models.r3d_model import CLASS_NAMES, CLASS_TO_IDX, predicted_indices
from .r3d_checkpoint import atomic_target, read_checkpoint, write_json
from .r3d_data import (RWF_SOURCE, SMOKE_SOURCE, clip_loader, sample_id, synthetic_dataset,
                       verified_validation_dataset)
from .r3d_inference import R3DPredictor
from .r3d_reports import plot_history
from .r3d_runtime import DEVICE_CHOICES, execution_environment
from src.evaluate import evaluate as shared_evaluate


logger = logging.getLogger(__name__)


def evaluate_checkpoint(checkpoint, output: Path, *, dataset_root: Path | None = None, device="auto",
                        batch_size=4, workers=0):
    if batch_size < 1 or workers < 0:
        raise ValueError("Use a positive batch size and nonnegative worker count")
    predictor = R3DPredictor(checkpoint, device)
    if predictor.source == RWF_SOURCE:
        if dataset_root is None or "val" not in predictor.dataset_audit:
            raise ValueError("Benchmark evaluation requires --dataset-root and a recorded validation manifest")
        dataset = verified_validation_dataset(dataset_root, predictor.dataset_audit["val"])
        sample_ids = [sample_id(filename, dataset_root) for filename, _ in dataset.samples]
    else:
        if dataset_root is not None or type(predictor.seed) is not int:
            raise ValueError("Smoke evaluation requires the generated validation tensors from the recorded seed")
        dataset = synthetic_dataset(predictor.seed, "val")
        sample_ids = [f"synthetic-val-{index:04d}" for index in range(len(dataset))]
    loader = clip_loader(dataset, batch_size=batch_size, workers=workers, shuffle=False,
                         seed=predictor.seed or 0, pin_memory=predictor.device.type == "cuda")
    targets, batches = [], []
    for clips, labels in tqdm(loader, desc=f"Evaluate on {predictor.device}", unit="batch"):
        targets.extend(labels.tolist())
        batches.append(predictor.probabilities(clips))
    probabilities = torch.cat(batches)
    predictions = predicted_indices(probabilities).tolist()
    # Both the official validation folders and the smoke fixture contain the two classes.
    output.mkdir(parents=True, exist_ok=True)
    tag = "r3d18_synthetic_smoke" if predictor.source == SMOKE_SOURCE else "r3d18_validation"
    metrics = shared_evaluate(targets, probabilities[:, 1].tolist(), name=tag, out_dir=str(output))
    with atomic_target(output / "predictions.csv") as temporary, temporary.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["sample_id", "ground_truth", "ground_truth_label", "predicted_class", "predicted_label",
                         "prob_nonfight", "prob_fight", "checkpoint_id", "source"])
        for index, truth, prediction, row in zip(sample_ids, targets, predictions, probabilities.tolist()):
            writer.writerow([index, truth, CLASS_NAMES[truth], prediction, CLASS_NAMES[prediction], *row,
                             predictor.checkpoint_id, predictor.source])
    report = {
        "source": predictor.source, "split": "validation", "samples": len(targets),
        "checkpoint_id": predictor.checkpoint_id, "checkpoint_epoch": predictor.epoch,
        "model_config": predictor.model_config, "class_to_idx": CLASS_TO_IDX,
        "preprocessing": predictor.preprocessing, "validation_audit": predictor.dataset_audit.get("val"),
        "environment": execution_environment(predictor.device), "metrics": metrics,
    }
    write_json(output / "evaluation.json", report)
    history = _recorded_history(predictor)
    if history:
        plot_history(history, predictor.source, output / "training_history.png")
    return report


def _recorded_history(predictor: R3DPredictor) -> list[dict]:
    # best.pt ends at its own epoch. A matching last.pt can supply subsequent epochs.
    last = predictor.path.parent / "last.pt"
    if predictor.run_id and last.is_file() and last.resolve() != predictor.path.resolve():
        try:
            payload = read_checkpoint(last)
        except (OSError, ValueError) as exc:
            logger.warning("Could not read subsequent history from %s: %s", last, exc)
        else:
            if payload.get("run_id") == predictor.run_id and payload["epoch"] >= predictor.epoch:
                return payload.get("history", predictor.history)
    return predictor.history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--device", choices=DEVICE_CHOICES, default="auto")
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--cpu-threads", type=int, default=4)
    args = parser.parse_args()
    if args.cpu_threads < 1:
        parser.error("--cpu-threads must be positive")
    torch.set_num_threads(args.cpu_threads)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    output = args.out_dir or args.checkpoint.parent / "evaluation"
    try:
        report = evaluate_checkpoint(args.checkpoint, output, dataset_root=args.dataset_root,
                                     device=args.device, batch_size=args.batch_size, workers=args.workers)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        parser.exit(1, f"Evaluation failed: {exc}\n")
    print(f"Wrote {report['source']} predictions and plots to {output}")


if __name__ == "__main__":
    main()
