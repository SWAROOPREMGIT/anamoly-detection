"""Measure offline preprocessing and synchronized R3D-18 forward latency."""

import argparse
import logging
import platform
import time
from pathlib import Path

import numpy as np
import torch

from .models.r3d_model import class_probabilities, count_parameters, predicted_indices
from .r3d_checkpoint import write_json
from .r3d_data import (RWF_SOURCE, SMOKE_SOURCE, rwf_dataset, synthetic_dataset,
                       validate_preprocessed_batch, verified_validation_dataset)
from .r3d_inference import R3DPredictor
from .r3d_runtime import DEVICE_CHOICES, autocast, execution_environment, synchronize


def latency_summary(samples: list[float]) -> dict:
    return {"samples": len(samples), "mean_ms": float(np.mean(samples)) * 1000,
            "median_ms": float(np.median(samples)) * 1000, "p95_ms": float(np.percentile(samples, 95)) * 1000}


def process_peak_bytes() -> int | None:
    try:
        from resource import RUSAGE_SELF, getrusage
    except ImportError:
        return None
    multiplier = {"Darwin": 1, "Linux": 1024}.get(platform.system())
    return getrusage(RUSAGE_SELF).ru_maxrss * multiplier if multiplier else None


def _prepare_validation_batch(root: Path, predictor, batch_size, sample_count):
    if predictor.source == RWF_SOURCE:
        dataset = verified_validation_dataset(root, predictor.dataset_audit.get("val"))
    else:
        dataset = rwf_dataset(root, "val")
    if batch_size > len(dataset):
        raise ValueError("The benchmark batch is larger than the validation split")
    indices = np.linspace(0, len(dataset) - 1, min(len(dataset), max(batch_size, sample_count)), dtype=int)
    dataset[int(indices[0])]  # Warm up the decoder before timing.
    clips, times = [], []
    for index in indices:
        start = time.perf_counter()
        clip, _ = dataset[int(index)]
        times.append(time.perf_counter() - start)
        if len(clips) < batch_size:
            clips.append(clip)
    return torch.stack(clips), latency_summary(times)


@torch.inference_mode()
def _forward_benchmark(predictor, batch, warmup, iterations, *, reduced=False):
    device = predictor.device
    for _ in range(warmup):
        with autocast(device, reduced):
            predictor.model(batch)
    synchronize(device)
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    times = []
    for _ in range(iterations):
        started = time.perf_counter()
        with autocast(device, reduced):
            logits = predictor.model(batch)
        synchronize(device)
        times.append(time.perf_counter() - started)
    stats = latency_summary(times)
    stats["clips_per_second"] = len(batch) * iterations / sum(times)
    stats["cuda_peak_allocated_bytes"] = torch.cuda.max_memory_allocated(device) if device.type == "cuda" else None
    stats["mps_allocated_bytes_after_forward"] = torch.mps.current_allocated_memory() if device.type == "mps" else None
    if reduced and logits.dtype != torch.float16:
        raise RuntimeError(f"{device.type} autocast did not produce float16 logits for this model")
    if not torch.isfinite(logits).all().item():
        raise RuntimeError("Benchmark produced non-finite logits")
    return stats, logits.float().cpu()


def benchmark(checkpoint, *, dataset_root: Path | None = None, device="auto", batch_size=1, warmup=3,
              iterations=10, preprocessing_samples=16, reduced_precision=False):
    if min(batch_size, warmup, iterations, preprocessing_samples) < 1:
        raise ValueError("Batch size, warm-up, iterations and preprocessing samples must be positive")
    predictor = R3DPredictor(checkpoint, device)
    device_type = predictor.device.type
    if reduced_precision and (device_type not in ("cuda", "mps")
                              or not torch.amp.autocast_mode.is_autocast_available(device_type)):
        raise ValueError("Reduced-precision comparison requires CUDA or MPS with autocast support")
    if dataset_root is None:
        data = synthetic_dataset(42, "val", samples=max(2, batch_size))
        clips, preprocessing = data.tensors[0][:batch_size], None
        source = SMOKE_SOURCE
    else:
        clips, preprocessing = _prepare_validation_batch(dataset_root, predictor, batch_size, preprocessing_samples)
        source = RWF_SOURCE
    validate_preprocessed_batch(clips)
    batch = clips.to(predictor.device)
    float32, reference_logits = _forward_benchmark(predictor, batch, warmup, iterations)
    result = {
        "input_source": source, "checkpoint_source": predictor.source, "checkpoint_id": predictor.checkpoint_id,
        "model_config": predictor.model_config, "preprocessing_contract": predictor.preprocessing["version"],
        "environment": execution_environment(predictor.device), "batch_size": batch_size, "warmup": warmup,
        "iterations": iterations, "parameters": count_parameters(predictor.model)["total"],
        "checkpoint_bytes": predictor.path.stat().st_size,
        "preprocessing_per_clip": preprocessing, "float32_forward_per_batch": float32,
    }
    if reduced_precision:
        fp16, reduced_logits = _forward_benchmark(predictor, batch, warmup, iterations, reduced=True)
        reference_probs, reduced_probs = class_probabilities(reference_logits), class_probabilities(reduced_logits)
        logits_diff, probs_diff = (reference_logits - reduced_logits).abs(), (reference_probs - reduced_probs).abs()
        fp16.update({
            "logit_max_abs_error": logits_diff.max().item(), "logit_mean_abs_error": logits_diff.mean().item(),
            "probability_max_abs_error": probs_diff.max().item(), "probability_mean_abs_error": probs_diff.mean().item(),
            "label_agreement": (predicted_indices(reference_probs) == predicted_indices(reduced_probs)).float().mean().item(),
        })
        result["autocast_fp16_forward_per_batch"] = fp16
    result["process_peak_rss_bytes"] = process_peak_bytes()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, help="Authorized offline validation clips. Omit for synthetic RGB.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--device", choices=DEVICE_CHOICES, default="auto")
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--preprocessing-samples", type=int, default=16)
    parser.add_argument("--reduced-precision", action="store_true", help="Compare accelerator autocast FP16 against FP32")
    parser.add_argument("--cpu-threads", type=int, default=4)
    args = parser.parse_args()
    if args.cpu_threads < 1:
        parser.error("--cpu-threads must be positive")
    torch.set_num_threads(args.cpu_threads)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    output = args.output or args.checkpoint.parent / "benchmark.json"
    try:
        result = benchmark(args.checkpoint, dataset_root=args.dataset_root, device=args.device, batch_size=args.batch_size,
                           warmup=args.warmup, iterations=args.iterations, preprocessing_samples=args.preprocessing_samples,
                           reduced_precision=args.reduced_precision)
        write_json(output, result)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        parser.exit(1, f"Benchmark failed: {exc}\n")
    latency = result["float32_forward_per_batch"]["median_ms"]
    print(f"{result['input_source']} on {result['environment']['device']} · median {latency:.2f} ms per batch · {output}")


if __name__ == "__main__":
    main()
