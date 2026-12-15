"""Device checks and reproducibility for the offline R3D-18 commands."""

import logging
import os
import platform
import random
from contextlib import nullcontext

import numpy as np
import torch
from torch.nn import functional as F

from .models.r3d_model import CLIP_SHAPE


DEVICE_CHOICES = ("auto", "cpu", "mps", "cuda")
logger = logging.getLogger(__name__)


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed % (2**32))
    torch.manual_seed(seed)
    torch.backends.cudnn.benchmark = False


def synchronize(device: torch.device) -> None:
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    elif device.type == "mps":
        torch.mps.synchronize()


def autocast(device: torch.device, enabled: bool):
    return torch.autocast(device_type=device.type, dtype=torch.float16) if enabled else nullcontext()


def _probe(model, device: torch.device, *, training: bool) -> None:
    # Exercise the actual clip geometry and, for training, the selected trainable blocks.
    mode = model.training
    buffers = {name: buffer.clone() for name, buffer in model.named_buffers()} if training else {}
    try:
        model.train(training)
        with torch.set_grad_enabled(training):
            clips = torch.zeros((1, *CLIP_SHAPE), device=device)
            logits = model(clips)
            if training:
                F.cross_entropy(logits, torch.zeros(1, dtype=torch.long, device=device)).backward()
            if not torch.isfinite(logits).all().item():
                raise RuntimeError("R3D-18 device probe produced non-finite logits")
        synchronize(device)
    finally:
        model.zero_grad(set_to_none=True)
        for name, buffer in model.named_buffers():
            if name in buffers:
                buffer.copy_(buffers[name])
        model.train(mode)


def place_model(model, requested: str, *, training: bool = False) -> torch.device:
    if requested not in DEVICE_CHOICES:
        raise ValueError(f"Device must be one of {DEVICE_CHOICES}")
    available = {"cuda": torch.cuda.is_available(), "mps": torch.backends.mps.is_available(), "cpu": True}
    if requested != "auto" and not available[requested]:
        raise RuntimeError(f"Requested device {requested} is unavailable in this PyTorch environment")
    candidates = ("cuda", "mps", "cpu") if requested == "auto" else (requested,)
    for name in candidates:
        if not available[name]:
            continue
        device = torch.device(name)
        try:
            if name == "mps" and os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK") == "1":
                raise RuntimeError("Unset PYTORCH_ENABLE_MPS_FALLBACK to verify native MPS execution")
            model.to(device)
            if name != "cpu":
                _probe(model, device, training=training)
            return device
        except (NotImplementedError, RuntimeError) as exc:
            reason = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
            if requested != "auto" or name == "cpu":
                raise RuntimeError(f"R3D-18 could not run on {name}: {reason}") from exc
            logger.warning("R3D-18 probe failed on %s (%s). Trying the next device.", name, reason)
            model.to("cpu")


def execution_environment(device: torch.device) -> dict:
    accelerator = None
    if device.type == "cuda":
        accelerator = torch.cuda.get_device_name(device)
    elif device.type == "mps":
        accelerator = torch.backends.mps.get_name()
    return {
        "device": str(device),
        "accelerator": accelerator,
        "machine": platform.machine(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "torch": str(torch.__version__),
        "cpu_threads": torch.get_num_threads(),
    }
