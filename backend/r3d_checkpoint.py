"""Atomically publish and validate records shared across the R3D-18 commands."""

import json
import pickle
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

import torch
from filelock import FileLock, Timeout

from .models.r3d_model import ARCHITECTURE, CLASS_TO_IDX, ModelConfig
from .r3d_data import RWF_SOURCE, SMOKE_SOURCE, preprocessing_metadata


FORMAT_VERSION = 1


@contextmanager
def atomic_target(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        yield temporary
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, document) -> None:
    with atomic_target(path) as temporary:
        temporary.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_checkpoint(path: Path, checkpoint: dict) -> None:
    with atomic_target(path) as temporary:
        torch.save(checkpoint, temporary)


def copy_checkpoint(source: Path, target: Path) -> None:
    if source.resolve() != target.resolve():
        with atomic_target(target) as temporary:
            shutil.copyfile(source, temporary)


@contextmanager
def lock_run(run_dir: Path):
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / ".training.lock"
    try:
        with FileLock(path, timeout=0):
            yield
    except Timeout as exc:
        raise ValueError(f"Another training session holds the lock for {run_dir}") from exc


def read_checkpoint(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"R3D-18 checkpoint not found: {path}")
    try:
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    except (OSError, RuntimeError, EOFError, pickle.UnpicklingError) as exc:
        raise ValueError(f"Unable to read R3D-18 checkpoint {path}: {exc}") from exc
    if not isinstance(checkpoint, dict) or checkpoint.get("format_version") != FORMAT_VERSION:
        raise ValueError(f"Unsupported R3D-18 checkpoint format: {path}")
    if checkpoint.get("architecture") != ARCHITECTURE:
        raise ValueError("Checkpoint architecture must be r3d_18")
    if checkpoint.get("class_to_idx") != CLASS_TO_IDX:
        raise ValueError("Checkpoint class mapping must be NonFight=0, Fight=1")
    if checkpoint.get("preprocessing") != preprocessing_metadata():
        raise ValueError("Checkpoint preprocessing does not match the supported RGB contract")
    if checkpoint.get("source") not in (RWF_SOURCE, SMOKE_SOURCE):
        raise ValueError("Checkpoint source must identify the benchmark or a synthetic smoke run")
    if (type(checkpoint.get("epoch")) is not int or checkpoint["epoch"] < 1
            or not isinstance(checkpoint.get("checkpoint_id"), str) or not checkpoint["checkpoint_id"]
            or not isinstance(checkpoint.get("model_state"), dict) or not checkpoint["model_state"]):
        raise ValueError("Checkpoint is missing a completed epoch, checkpoint ID or model weights")
    try:
        ModelConfig(**checkpoint["model_config"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid checkpoint model configuration: {exc}") from exc
    return checkpoint
