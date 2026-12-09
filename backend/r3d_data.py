"""R3D-18 adapter around the repository's shared RGB data pipeline."""

import argparse
import hashlib
import json
from copy import copy
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, TensorDataset
from tqdm import tqdm

from src import preprocess
from src.dataset import CLASSES, VideoDataset

from .models.r3d_model import CLASS_NAMES, CLIP_SHAPE, KINETICS_WEIGHTS, validate_batch


RWF_SOURCE = "rwf2000_validation"
SMOKE_SOURCE = "synthetic_smoke"
VIDEO_EXTENSIONS = {".avi", ".mp4"}


def preprocessing_metadata() -> dict:
    reference = KINETICS_WEIGHTS.transforms()
    shared_shape = (3, preprocess.NUM_FRAMES, preprocess.SIZE, preprocess.SIZE)
    if shared_shape != CLIP_SHAPE or tuple(CLASSES) != CLASS_NAMES:
        raise RuntimeError("The shared RGB shape or class order changed. Coordinate a new R3D input contract.")
    if not (np.allclose(preprocess.MEAN, reference.mean, rtol=0, atol=1e-7)
            and np.allclose(preprocess.STD, reference.std, rtol=0, atol=1e-7)):
        raise RuntimeError("The shared RGB normalization differs from R3D-18 Kinetics-400 weights.")
    return {
        "version": "shared-rgb-v1",
        "clip_shape": list(CLIP_SHAPE),
        "dtype": "float32",
        "color": "RGB",
        "sampling": "uniform across decoded frames with repeats for short clips",
        "resize": "OpenCV direct bilinear resize to 112x112",
        "pixel_scale": 255,
        "mean": list(reference.mean),
        "std": list(reference.std),
        "training_augmentation": "shared horizontal flip, crop, and brightness adjustment",
    }


def validate_preprocessed_batch(clips: torch.Tensor) -> None:
    validate_batch(clips)
    if not torch.isfinite(clips).all().item():
        raise ValueError("Preprocessed clips contain NaN or infinite values")


def rwf_dataset(root: Path, split: str) -> VideoDataset:
    preprocessing_metadata()
    if split not in ("train", "val"):
        raise ValueError("Expected an official train or val partition")
    root = root.resolve()
    split_dir = root / split
    for name in CLASS_NAMES:
        if not (split_dir / name).is_dir():
            raise FileNotFoundError(f"Missing RWF-2000 class folder: {split_dir / name}")
    extra = sorted(path.name for path in split_dir.iterdir()
                   if path.is_dir() and not path.name.startswith(".") and path.name not in CLASS_NAMES)
    if extra:
        raise ValueError(f"Unexpected label folders in {split_dir}: {', '.join(extra)}")
    dataset = VideoDataset(root=root, split=split)
    counts = dict.fromkeys(CLASS_NAMES, 0)
    for filename, label in dataset.samples:
        path = Path(filename)
        if not path.is_file() or type(label) is not int or not 0 <= label < len(CLASS_NAMES):
            raise ValueError(f"Invalid dataset sample: {path}")
        if path.parent.name != CLASS_NAMES[label] or path.suffix.lower() not in VIDEO_EXTENSIONS:
            raise ValueError(f"Unexpected label or extension for {path}")
        counts[CLASS_NAMES[label]] += 1
    for name, count in counts.items():
        if count == 0:
            raise ValueError(f"No AVI or MP4 videos found in {split_dir / name}")
    return dataset


def inspect_split(dataset: VideoDataset, root: Path, split: str, *, decode: bool, seen: dict) -> dict:
    """Fingerprint a split and reject exact duplicates across splits or conflicting labels."""
    manifest = hashlib.sha256()
    counts = dict.fromkeys(CLASS_NAMES, 0)
    duplicates = 0
    root = root.resolve()
    # Audit deterministic preprocessing for both splits without consuming augmentation RNG.
    unaugmented = copy(dataset)
    unaugmented.train = False
    mean = torch.from_numpy(preprocess.MEAN)[:, None, None, None]
    std = torch.from_numpy(preprocess.STD)[:, None, None, None]
    low, high = -mean / std - 1e-5, (1 - mean) / std + 1e-5
    samples = enumerate(dataset.samples)
    for index, (filename, label) in tqdm(samples, total=len(dataset), desc=f"Check {split}", leave=False):
        path = Path(filename)
        relative = path.relative_to(root).as_posix()
        with path.open("rb") as video:
            digest = hashlib.file_digest(video, "sha256").hexdigest()
        previous = seen.get(digest)
        if previous is not None:
            previous_split, previous_label, previous_path = previous
            if previous_split != split or previous_label != label:
                raise ValueError(f"Exact duplicate across splits or conflicting labels: {previous_path} and {relative}")
            duplicates += 1
        else:
            seen[digest] = (split, label, relative)
        manifest.update(json.dumps([relative, label, digest], ensure_ascii=True).encode("ascii") + b"\n")
        counts[CLASS_NAMES[label]] += 1
        if decode:
            try:
                clip, decoded_label = unaugmented[index]
                validate_preprocessed_batch(clip.unsqueeze(0))
                if decoded_label != label or ((clip < low) | (clip > high)).any().item():
                    raise ValueError("label or normalized pixel range is inconsistent")
            except (ValueError, TypeError, RuntimeError) as exc:
                raise ValueError(f"Invalid decoded clip {relative}: {exc}") from exc
    return {"counts": counts, "sha256": manifest.hexdigest(), "exact_duplicates_within_class": duplicates}


def audit_rwf(root: Path, *, decode: bool = True):
    datasets = {split: rwf_dataset(root, split) for split in ("train", "val")}
    seen = {}
    audit = {split: inspect_split(dataset, root, split, decode=decode, seen=seen)
             for split, dataset in datasets.items()}
    return datasets, audit


def verified_validation_dataset(root: Path, expected_audit: dict) -> VideoDataset:
    dataset = rwf_dataset(root, "val")
    observed = inspect_split(dataset, root, "val", decode=False, seen={})
    if observed != expected_audit:
        raise ValueError("Validation split differs from the split recorded in the checkpoint")
    return dataset


def sample_id(filename: str, root: Path) -> str:
    relative = Path(filename).relative_to(root.resolve()).as_posix()
    return hashlib.sha256(relative.encode("utf-8")).hexdigest()[:24]


def synthetic_dataset(seed: int, split: str, samples: int = 2) -> TensorDataset:
    """Deterministic colored noise to exercise the model and loaders."""
    if split not in ("train", "val") or samples < 2:
        raise ValueError("Synthetic train and val each require at least two samples")
    generator = torch.Generator().manual_seed(seed + (1 if split == "val" else 0))
    pixels = torch.rand((samples, *CLIP_SHAPE), generator=generator)
    mean = torch.from_numpy(preprocess.MEAN)[None, :, None, None, None]
    std = torch.from_numpy(preprocess.STD)[None, :, None, None, None]
    return TensorDataset((pixels - mean) / std, torch.arange(samples) % len(CLASS_NAMES))


def clip_loader(dataset, *, batch_size: int, workers: int, shuffle: bool, seed: int, pin_memory: bool):
    # PyTorch seeds Python and NumPy in each spawned worker from this generator.
    return DataLoader(dataset, batch_size=batch_size, num_workers=workers, shuffle=shuffle,
                      generator=torch.Generator().manual_seed(seed), pin_memory=pin_memory)


def main():
    parser = argparse.ArgumentParser(description="Audit the authorized offline RWF-2000 train and val splits")
    parser.add_argument("--dataset-root", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(2)
    try:
        _, audit = audit_rwf(args.dataset_root)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"Dataset audit failed: {exc}\n")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
