"""
Model inference adapters for real-time violence & anomaly detection.

Supports:
    A. DummyClassifier (deterministic motion-based test baseline; clearly flagged `is_dummy=True`)
    B. ThreeDCNNInference (Abhijith's 3D CNN: input `(B, 3, 16, 112, 112)`)
    C. TwoStreamInference (Premswaroop's Two-Stream: RGB `(B, 3, 16, 112, 112)` + Flow `(B, 2, 16, 112, 112)`)

Class convention (matching `src/dataset.py`):
    0 = NonFight
    1 = Fight
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Protocol, Sequence, Tuple, Union

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from precompute_flow import compute_flow_clip
from preprocess import NUM_FRAMES, SIZE, preprocess_clip


@dataclass
class PredictionResult:
    """Standardized inference output returned by all model adapters."""

    predicted_class: str
    class_index: int
    fight_confidence: float
    nonfight_confidence: float
    model_name: str
    latency_ms: float
    is_dummy: bool = False


class InferenceModel(Protocol):
    """Protocol implemented by all inference adapters."""

    model_name: str
    is_dummy: bool

    def predict(self, frames_bgr: Sequence[np.ndarray]) -> PredictionResult:
        ...


def _outputs_to_probs(raw_output: np.ndarray) -> Tuple[float, float]:
    """
    Convert model output (logits or probabilities) into `(nonfight_prob, fight_prob)`.

    Guards against double-softmax: applies softmax/sigmoid ONLY if the values are not
    already normalized probabilities in [0, 1] summing to ~1.0.
    """
    arr = np.asarray(raw_output, dtype=np.float64).squeeze()

    if arr.ndim == 0:
        val = float(arr)
        fight_prob = val if 0.0 <= val <= 1.0 else float(1.0 / (1.0 + np.exp(-np.clip(val, -30.0, 30.0))))
        return round(1.0 - fight_prob, 6), round(fight_prob, 6)

    if arr.shape[0] < 2:
        val = float(arr[0])
        fight_prob = val if 0.0 <= val <= 1.0 else float(1.0 / (1.0 + np.exp(-np.clip(val, -30.0, 30.0))))
        return round(1.0 - fight_prob, 6), round(fight_prob, 6)

    pair = arr[:2]
    is_prob_dist = bool(
        np.all(pair >= 0.0)
        and np.all(pair <= 1.0)
        and abs(float(np.sum(pair)) - 1.0) <= 1e-3
    )
    if is_prob_dist:
        return float(pair[0]), float(pair[1])

    # Apply numerically stable softmax to raw logits
    shifted = pair - np.max(pair)
    exps = np.exp(shifted)
    probs = exps / np.sum(exps)
    return float(probs[0]), float(probs[1])


def prepare_rgb_tensor(
    frames_bgr: Sequence[np.ndarray],
    num_frames: int = NUM_FRAMES,
    image_size: int = SIZE,
):
    """
    Convert BGR frame sequence into `(1, 3, 16, 112, 112)` float32 tensor
    using `src/preprocess.preprocess_clip` (shared with Akshay's training pipeline).
    """
    import torch

    frames_rgb = [cv2.cvtColor(f, cv2.COLOR_BGR2RGB) for f in frames_bgr]
    clip = preprocess_clip(frames_rgb, num=num_frames, size=image_size)
    return torch.from_numpy(clip).unsqueeze(0).float()


def prepare_flow_tensor(
    frames_bgr: Sequence[np.ndarray],
    num_frames: int = NUM_FRAMES,
    image_size: int = SIZE,
):
    """
    Convert BGR frame sequence into `(1, 2, 16, 112, 112)` float32 optical flow tensor
    using `src/precompute_flow.compute_flow_clip`.
    """
    import torch

    frames_rgb = [cv2.cvtColor(f, cv2.COLOR_BGR2RGB) for f in frames_bgr]
    flow = compute_flow_clip(frames_rgb, num=num_frames, size=image_size).astype(np.float32)
    return torch.from_numpy(flow).unsqueeze(0).float()


class DummyClassifier:
    """
    Deterministic motion-intensity classifier for pipeline testing before trained
    model integration. Explicitly marks predictions with `is_dummy=True`.
    """

    model_name = "DummyClassifier (TEST ONLY)"
    is_dummy = True

    def __init__(
        self,
        motion_threshold: float = 0.045,
        sensitivity: float = 120.0,
    ) -> None:
        self.motion_threshold = motion_threshold
        self.sensitivity = sensitivity

    def predict(self, frames_bgr: Sequence[np.ndarray]) -> PredictionResult:
        t0 = time.perf_counter()
        if len(frames_bgr) < 2:
            latency = (time.perf_counter() - t0) * 1000.0
            return PredictionResult(
                predicted_class="NonFight",
                class_index=0,
                fight_confidence=0.05,
                nonfight_confidence=0.95,
                model_name=self.model_name,
                latency_ms=round(latency, 2),
                is_dummy=True,
            )

        small = [
            cv2.resize(f, (64, 64)).astype(np.float32) / 255.0 for f in frames_bgr
        ]
        diffs = np.diff(np.stack(small, axis=0), axis=0)
        motion = float(np.mean(np.abs(diffs)))

        logit = (motion - self.motion_threshold) * self.sensitivity
        fight_prob = float(1.0 / (1.0 + np.exp(-np.clip(logit, -20.0, 20.0))))
        nonfight_prob = 1.0 - fight_prob

        cls_idx = 1 if fight_prob >= 0.5 else 0
        cls_name = "Fight" if cls_idx == 1 else "NonFight"
        latency = (time.perf_counter() - t0) * 1000.0

        return PredictionResult(
            predicted_class=cls_name,
            class_index=cls_idx,
            fight_confidence=round(fight_prob, 4),
            nonfight_confidence=round(nonfight_prob, 4),
            model_name=self.model_name,
            latency_ms=round(latency, 2),
            is_dummy=True,
        )


def _resolve_device(device: str) -> str:
    import torch

    if device == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    return device


def _load_torch_module(
    weights_path: Union[str, Path],
    model_builder: Optional[Callable[[], Any]] = None,
) -> Any:
    """
    Load a PyTorch nn.Module / TorchScript archive or state_dict (with `model_builder`).
    """
    import torch

    path = Path(weights_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Model checkpoint not found at {path}. "
            "Place Abhijith's or Premswaroop's trained .pt/.pth file there or use --model dummy."
        )

    try:
        scripted = torch.jit.load(str(path), map_location="cpu")
        return scripted
    except Exception:
        pass

    obj = torch.load(str(path), map_location="cpu", weights_only=False)
    if hasattr(obj, "eval"):
        return obj

    if isinstance(obj, dict):
        state_dict = obj.get("model_state_dict") or obj.get("state_dict") or obj
        if model_builder is None:
            raise ValueError(
                f"Checkpoint {path} contains a state_dict; pass `model_builder` matching "
                "the teammate's model architecture to instantiate it before loading weights."
            )
        model = model_builder()
        model.load_state_dict(state_dict)
        return model

    raise TypeError(f"Unsupported checkpoint format in {path}: {type(obj).__name__}")


class ThreeDCNNInference:
    """
    Inference adapter for Abhijith's 3D CNN model.
    Expects RGB clip tensor `(B, 3, 16, 112, 112)`.
    """

    model_name = "Abhijith-3DCNN"
    is_dummy = False

    def __init__(
        self,
        model: Any,
        device: str = "auto",
        num_frames: int = NUM_FRAMES,
        image_size: int = SIZE,
    ) -> None:
        self.device = _resolve_device(device)
        self.num_frames = num_frames
        self.image_size = image_size
        self.model = model.to(self.device)
        self.model.eval()

    @classmethod
    def from_checkpoint(
        cls,
        weights_path: Union[str, Path],
        model_builder: Optional[Callable[[], Any]] = None,
        device: str = "auto",
    ) -> "ThreeDCNNInference":
        module = _load_torch_module(weights_path, model_builder=model_builder)
        return cls(module, device=device)

    def predict(self, frames_bgr: Sequence[np.ndarray]) -> PredictionResult:
        import torch

        t0 = time.perf_counter()
        rgb_tensor = prepare_rgb_tensor(
            frames_bgr, num_frames=self.num_frames, image_size=self.image_size
        ).to(self.device)

        with torch.no_grad():
            raw = self.model(rgb_tensor).detach().cpu().numpy()

        nonfight_prob, fight_prob = _outputs_to_probs(raw)
        cls_idx = 1 if fight_prob >= 0.5 else 0
        cls_name = "Fight" if cls_idx == 1 else "NonFight"
        latency = (time.perf_counter() - t0) * 1000.0

        return PredictionResult(
            predicted_class=cls_name,
            class_index=cls_idx,
            fight_confidence=round(fight_prob, 4),
            nonfight_confidence=round(nonfight_prob, 4),
            model_name=self.model_name,
            latency_ms=round(latency, 2),
            is_dummy=False,
        )


class TwoStreamInference:
    """
    Inference adapter for Premswaroop's Two-Stream (RGB + Optical Flow) model.
    Expects RGB `(B, 3, 16, 112, 112)` and Flow `(B, 2, 16, 112, 112)`.
    """

    model_name = "Premswaroop-TwoStream"
    is_dummy = False

    def __init__(
        self,
        model: Any,
        device: str = "auto",
        num_frames: int = NUM_FRAMES,
        image_size: int = SIZE,
    ) -> None:
        self.device = _resolve_device(device)
        self.num_frames = num_frames
        self.image_size = image_size
        self.model = model.to(self.device)
        self.model.eval()

    @classmethod
    def from_checkpoint(
        cls,
        weights_path: Union[str, Path],
        model_builder: Optional[Callable[[], Any]] = None,
        device: str = "auto",
    ) -> "TwoStreamInference":
        module = _load_torch_module(weights_path, model_builder=model_builder)
        return cls(module, device=device)

    def predict(self, frames_bgr: Sequence[np.ndarray]) -> PredictionResult:
        import torch

        t0 = time.perf_counter()
        rgb_tensor = prepare_rgb_tensor(
            frames_bgr, num_frames=self.num_frames, image_size=self.image_size
        ).to(self.device)
        flow_tensor = prepare_flow_tensor(
            frames_bgr, num_frames=self.num_frames, image_size=self.image_size
        ).to(self.device)

        with torch.no_grad():
            if hasattr(self.model, "predict_fusion"):
                raw = self.model.predict_fusion(rgb_tensor, flow_tensor).detach().cpu().numpy()
            else:
                raw = self.model(rgb_tensor, flow_tensor).detach().cpu().numpy()

        nonfight_prob, fight_prob = _outputs_to_probs(raw)
        cls_idx = 1 if fight_prob >= 0.5 else 0
        cls_name = "Fight" if cls_idx == 1 else "NonFight"
        latency = (time.perf_counter() - t0) * 1000.0

        return PredictionResult(
            predicted_class=cls_name,
            class_index=cls_idx,
            fight_confidence=round(fight_prob, 4),
            nonfight_confidence=round(nonfight_prob, 4),
            model_name=self.model_name,
            latency_ms=round(latency, 2),
            is_dummy=False,
        )


def create_inference_engine(
    model_type: str = "dummy",
    weights_path: Union[str, Path] = "",
    device: str = "auto",
    motion_threshold: float = 0.045,
    sensitivity: float = 120.0,
    model_builder: Optional[Callable[[], Any]] = None,
) -> InferenceModel:
    """Create the requested inference adapter (`dummy`, `3dcnn`, or `twostream`)."""
    kind = model_type.strip().lower()
    if kind == "dummy":
        return DummyClassifier(
            motion_threshold=motion_threshold, sensitivity=sensitivity
        )
    if kind == "3dcnn":
        if not weights_path:
            raise ValueError("weights_path is required for `3dcnn` model.")
        return ThreeDCNNInference.from_checkpoint(
            weights_path, model_builder=model_builder, device=device
        )
    if kind == "twostream":
        if not weights_path:
            raise ValueError("weights_path is required for `twostream` model.")
        return TwoStreamInference.from_checkpoint(
            weights_path, model_builder=model_builder, device=device
        )
    raise ValueError(f"Unsupported model_type '{model_type}'. Expected dummy, 3dcnn, or twostream.")
