import csv
from dataclasses import replace
from pathlib import Path

import pytest
import torch

from backend.benchmark_r3d import benchmark
from backend.evaluate_r3d import evaluate_checkpoint
from backend.models.r3d_model import CLASS_NAMES, CLIP_SHAPE, ModelConfig, build_model, class_probabilities
from backend.r3d_checkpoint import read_checkpoint, write_checkpoint
from backend.r3d_data import SMOKE_SOURCE, sample_id, synthetic_dataset
from backend.r3d_inference import R3DPredictor
from backend.r3d_reports import comparison_table
from backend.train_r3d import train


def test_checkpoint_round_trip_preserves_probabilities(smoke_run):
    root, config = smoke_run
    checkpoint = root / "best.pt"
    payload = read_checkpoint(checkpoint)
    original = build_model(ModelConfig(**payload["model_config"]), load_pretrained=False)
    original.load_state_dict(payload["model_state"])
    batch, _ = synthetic_dataset(config.seed, "val").tensors
    with torch.inference_mode():
        expected = class_probabilities(original.eval()(batch))
    predictor = R3DPredictor(checkpoint, "cpu")
    torch.testing.assert_close(predictor.probabilities(batch), expected, rtol=0, atol=0)
    result = predictor.predict(batch[0])[0]
    assert result["label"] in CLASS_NAMES
    assert result["probability"] == result["probabilities"][result["label"]]
    assert sum(result["probabilities"].values()) == pytest.approx(1.0)


def test_invalid_inputs_and_missing_checkpoint(smoke_run):
    root, _ = smoke_run
    with pytest.raises(FileNotFoundError, match="checkpoint not found"):
        R3DPredictor(root / "missing.pt")
    predictor = R3DPredictor(root / "best.pt", "cpu")
    with pytest.raises(ValueError, match="normalized|NaN"):
        predictor.predict(torch.full((1, *CLIP_SHAPE), torch.nan))
    with pytest.raises(ValueError, match="batch shaped"):
        predictor.predict(torch.zeros(1, 3, 8, 112, 112))


def test_changed_class_mapping_is_rejected(smoke_run, tmp_path):
    root, _ = smoke_run
    checkpoint = read_checkpoint(root / "best.pt")
    checkpoint["class_to_idx"] = {"Fight": 0, "NonFight": 1}
    wrong = tmp_path / "wrong.pt"
    write_checkpoint(wrong, checkpoint)
    with pytest.raises(ValueError, match="class mapping"):
        R3DPredictor(wrong)


def test_evaluation_and_comparison_export(smoke_run, tmp_path):
    root, _ = smoke_run
    report = evaluate_checkpoint(root / "best.pt", tmp_path, device="cpu", batch_size=1)
    assert report["source"] == SMOKE_SOURCE
    assert report["metrics"]["f1"] == read_checkpoint(root / "best.pt")["metrics"]["validation"]["f1"]
    with (tmp_path / "predictions.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["ground_truth_label"] for row in rows] == list(CLASS_NAMES)
    assert all(row["checkpoint_id"] == report["checkpoint_id"] for row in rows)
    assert {file.name for file in tmp_path.glob("*.png")} == {
        "training_history.png", "r3d18_synthetic_smoke_confusion.png", "r3d18_synthetic_smoke_roc.png",
    }
    comparison = tmp_path / "comparison.csv"
    assert comparison_table(root, comparison, SMOKE_SOURCE) == 1
    with comparison.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["source"] == SMOKE_SOURCE
    assert Path(row["checkpoint"]) == root / "best.pt"


def test_offline_benchmark_times_forward_and_preprocessing(smoke_run, tiny_rwf):
    root, _ = smoke_run
    stats = benchmark(root / "best.pt", dataset_root=tiny_rwf, device="cpu", warmup=1, iterations=2)
    assert stats["checkpoint_source"] == SMOKE_SOURCE
    assert stats["parameters"] == 33_167_298
    assert stats["checkpoint_bytes"] > 0
    assert stats["float32_forward_per_batch"]["samples"] == 2
    assert stats["float32_forward_per_batch"]["p95_ms"] > 0
    assert stats["preprocessing_per_clip"]["samples"] == 2


def test_train_and_export_with_generated_video_layout(smoke_run, tiny_rwf, tmp_path):
    # Exercise the real loader branch with generated fixtures in a temporary directory.
    _, config = smoke_run
    run_dir = tmp_path / "generated-video-run"
    config = replace(config, synthetic=False, dataset_root=str(tiny_rwf), run_dir=str(run_dir))
    train(config)
    checkpoint, output = run_dir / "best.pt", run_dir / "evaluation"
    report = evaluate_checkpoint(checkpoint, output, dataset_root=tiny_rwf, device="cpu", batch_size=1)
    assert report["samples"] == 2
    assert report["validation_audit"]["counts"] == {"NonFight": 1, "Fight": 1}
    val_paths = [tiny_rwf / f"val/{label}/clip.avi" for label in CLASS_NAMES]
    with (output / "predictions.csv").open(newline="", encoding="utf-8") as handle:
        assert [row["sample_id"] for row in csv.DictReader(handle)] == [sample_id(str(path), tiny_rwf) for path in val_paths]
    with val_paths[0].open("ab") as video:
        video.write(b"changed fixture content")
    with pytest.raises(ValueError, match="Validation split differs"):
        evaluate_checkpoint(checkpoint, output, dataset_root=tiny_rwf, device="cpu")
