"""
Model adapter interface, deterministic dummy classifier, and adapters for
ConvLSTM, Abhijith's R3D-18, and Premswaroop's Two-Stream ResNet18 models.

Each adapter owns its own preprocessing, input tensor validation, and output
normalization so incompatible model interfaces (4-class vs 2-class,
(B, 16, 64, 64, 3) vs (1, 3, 16, 112, 112) vs RGB+OpticalFlow) stay cleanly
isolated without altering any original model architecture.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

if __package__ and __package__.startswith("backend."):
    from ..config import Config
    from ..services.video_processor import preprocess_frames
else:
    from config import Config
    from services.video_processor import preprocess_frames

logger = logging.getLogger(__name__)

# Shared Kinetics-400 normalization constants (matching src/preprocess.py)
R3D_RESIZE_SIZE = 128
R3D_IMG_SIZE = 112
R3D_MEAN = np.array([0.43216, 0.394666, 0.37645], dtype=np.float32)
R3D_STD = np.array([0.22803, 0.22145, 0.216989], dtype=np.float32)


class ModelNotReadyError(RuntimeError):
    """Raised when inference is requested on an unconfigured or unloaded production model."""


def _sample_or_pad_frames(frames_bgr: List[np.ndarray], target_length: int) -> List[np.ndarray]:
    if not frames_bgr:
        raise ValueError("Cannot preprocess an empty frame list.")
    if len(frames_bgr) == target_length:
        return list(frames_bgr)
    indices = np.linspace(0, len(frames_bgr) - 1, target_length).astype(int)
    return [frames_bgr[i] for i in indices]


class BaseModelAdapter(ABC):
    """Common interface for real-time clip classification models."""

    mode: str = "base"
    name: str = "BaseAdapter"

    def __init__(
        self,
        class_labels: Sequence[str],
        anomaly_classes: Sequence[str],
    ) -> None:
        self.class_labels = list(class_labels)
        self.anomaly_classes = set(anomaly_classes)
        self.is_trained: bool = False
        self.is_dummy: bool = False
        self.load_error: Optional[str] = None

    @abstractmethod
    def preprocess(self, frames_bgr: List[np.ndarray]) -> Any:
        """Convert raw BGR OpenCV frames into model-specific input tensors."""

    @abstractmethod
    def predict_clip(self, frames_bgr: List[np.ndarray]) -> Dict[str, Any]:
        """Run inference on a single clip of BGR frames."""

    def get_info(self) -> Dict[str, Any]:
        """Return adapter metadata for diagnostics and status endpoints."""
        return {
            "name": self.name,
            "mode": self.mode,
            "is_trained": self.is_trained,
            "is_dummy": self.is_dummy,
            "class_labels": self.class_labels,
            "anomaly_classes": sorted(self.anomaly_classes),
            "load_error": self.load_error,
        }

    def _format_result(
        self,
        probabilities: Dict[str, float],
        *,
        override_label: Optional[str] = None,
        override_confidence: Optional[float] = None,
    ) -> Dict[str, Any]:
        if override_label is not None and override_confidence is not None:
            predicted_class = override_label
            confidence = round(float(override_confidence), 4)
        else:
            predicted_class = max(probabilities, key=probabilities.get)  # type: ignore[arg-type]
            confidence = round(float(probabilities[predicted_class]), 4)

        return {
            "class": predicted_class,
            "confidence": confidence,
            "all_probabilities": {
                lbl: round(float(probabilities.get(lbl, 0.0)), 4)
                for lbl in self.class_labels
            },
            "is_anomaly": predicted_class in self.anomaly_classes,
            "model_mode": self.mode,
            "is_dummy": self.is_dummy,
            "is_trained": self.is_trained,
        }


class DummyClassifierAdapter(BaseModelAdapter):
    """
    Deterministic dummy classifier for verifying real-time monitoring,
    sliding-window sequencing, consecutive-clip validation, cooldown, and alerts
    without requiring trained model weights or real cameras.

    Never uses randomness and always identifies itself as a non-production dummy.
    """

    mode = "dummy"
    name = "DeterministicDummyClassifier (Test Mode - Not Production)"

    PRESET_SCENARIOS: Dict[str, List[Tuple[str, float]]] = {
        "normal": [("Normal Activity", 0.95)],
        "negative_sequence": [("Normal Activity", 0.94)],
        "positive_sequence": [("Fight", 0.91)],
        "interrupted_sequence": [
            ("Fight", 0.91),
            ("Normal Activity", 0.45),
            ("Fight", 0.95),
        ],
        "interrupted_then_confirmed": [
            ("Fight", 0.91),
            ("Normal Activity", 0.45),
            ("Fight", 0.95),
            ("Fight", 0.89),
            ("Fight", 0.92),
        ],
        "alternating": [
            ("Fight", 0.90),
            ("Normal Activity", 0.92),
        ],
        "low_confidence_anomaly": [("Fight", 0.65)],
    }

    def __init__(
        self,
        class_labels: Optional[Sequence[str]] = None,
        anomaly_classes: Optional[Sequence[str]] = None,
        scenario: str = "normal",
        scripted_predictions: Optional[Sequence[Tuple[str, float]]] = None,
        sequence_length: int = 16,
        image_size: int = 64,
    ) -> None:
        labels = list(class_labels or Config.CLASS_LABELS)
        anomalies = list(anomaly_classes or Config.ANOMALY_CLASSES)
        super().__init__(labels, anomalies)
        self.is_trained = False
        self.is_dummy = True
        self.sequence_length = sequence_length
        self.image_size = image_size
        self._call_count = 0
        self._script: List[Tuple[str, float]] = []
        self.scenario = scenario.strip().lower()
        self.set_scenario(self.scenario, scripted_predictions=scripted_predictions)

    def set_scenario(
        self,
        scenario: str,
        scripted_predictions: Optional[Sequence[Tuple[str, float]]] = None,
    ) -> None:
        self.scenario = scenario.strip().lower()
        self._call_count = 0
        if scripted_predictions is not None:
            self._script = [(str(lbl), float(conf)) for lbl, conf in scripted_predictions]
            return

        if self.scenario == "scripted":
            env_script = os.environ.get("DUMMY_SCRIPT_JSON", "").strip()
            if env_script:
                parsed = json.loads(env_script)
                self._script = [(str(item["class"]), float(item["confidence"])) for item in parsed]
                return

        if self.scenario not in self.PRESET_SCENARIOS:
            raise ValueError(
                f"Unknown dummy scenario '{scenario}'. Valid options: "
                f"{sorted(list(self.PRESET_SCENARIOS.keys()) + ['scripted'])}"
            )
        self._script = list(self.PRESET_SCENARIOS[self.scenario])

    def reset(self) -> None:
        self._call_count = 0

    def preprocess(self, frames_bgr: List[np.ndarray]) -> np.ndarray:
        """Accept raw BGR frames and normalize into deterministic (1, T, H, W, 3)."""
        sampled = _sample_or_pad_frames(frames_bgr, self.sequence_length)
        processed = preprocess_frames(sampled, image_size=self.image_size)
        return np.array([processed], dtype=np.float32)

    def predict_clip(self, frames_bgr: List[np.ndarray]) -> Dict[str, Any]:
        # Validate input shape/preprocessing consistently with real adapters
        _ = self.preprocess(frames_bgr)

        if not self._script:
            target_class, confidence = ("Normal Activity", 0.95)
        else:
            idx = self._call_count % len(self._script)
            target_class, confidence = self._script[idx]
        self._call_count += 1

        confidence = float(np.clip(confidence, 0.0, 1.0))
        remaining = max(0.0, 1.0 - confidence)
        other_labels = [lbl for lbl in self.class_labels if lbl != target_class]
        probs: Dict[str, float] = {lbl: 0.0 for lbl in self.class_labels}
        probs[target_class] = confidence
        if other_labels:
            share = remaining / len(other_labels)
            for lbl in other_labels:
                probs[lbl] = share

        result = self._format_result(
            probs,
            override_label=target_class,
            override_confidence=confidence,
        )
        result["scenario"] = self.scenario
        result["clip_step"] = self._call_count
        return result


class ConvLSTMAdapter(BaseModelAdapter):
    """
    Adapter for the existing 4-class Keras ConvLSTM model.
    Expects input shape (batch, 16, 64, 64, 3) RGB float32 in [0, 1].
    """

    mode = "convlstm"
    name = "ConvLSTM_AnomalyDetector"

    def __init__(
        self,
        model_path: Optional[str] = None,
        sequence_length: int = 16,
        image_size: int = 64,
        class_labels: Optional[Sequence[str]] = None,
        anomaly_classes: Optional[Sequence[str]] = None,
    ) -> None:
        super().__init__(
            class_labels or Config.CLASS_LABELS,
            anomaly_classes or Config.ANOMALY_CLASSES,
        )
        self.model_path = model_path or Config.MODEL_PATH
        self.sequence_length = sequence_length
        self.image_size = image_size
        self._model: Optional[Any] = None
        self._load()

    def _load(self) -> None:
        if not os.path.isfile(self.model_path):
            self.load_error = f"ConvLSTM checkpoint not found at {self.model_path}"
            self.is_trained = False
            return
        try:
            import tensorflow as tf
            self._model = tf.keras.models.load_model(self.model_path)
            self.is_trained = True
            self.load_error = None
            logger.info("ConvLSTM model loaded from %s", self.model_path)
        except Exception as exc:
            self._model = None
            self.is_trained = False
            self.load_error = f"Failed to load ConvLSTM model: {exc}"
            logger.warning(self.load_error)

    def preprocess(self, frames_bgr: List[np.ndarray]) -> np.ndarray:
        sampled = _sample_or_pad_frames(frames_bgr, self.sequence_length)
        processed = preprocess_frames(sampled, image_size=self.image_size)
        return np.array([processed], dtype=np.float32)

    def predict_clip(self, frames_bgr: List[np.ndarray]) -> Dict[str, Any]:
        if not self.is_trained or self._model is None:
            raise ModelNotReadyError(self.load_error or "ConvLSTM model is not loaded.")

        batch = self.preprocess(frames_bgr)
        raw = self._model.predict(batch, verbose=0)[0]
        probs = {lbl: float(p) for lbl, p in zip(self.class_labels, raw.tolist())}
        return self._format_result(probs)


class R3D18Adapter(BaseModelAdapter):
    """
    Adapter for Abhijith's 2-class PyTorch R3D-18 model (NonFight, Fight).
    Expects input tensor shape (1, 3, 16, 112, 112) float32 normalized with
    Kinetics-400 mean/std matching src/preprocess.py.
    """

    mode = "r3d18"
    name = "R3D-18 (Abhijith 3D CNN)"

    def __init__(
        self,
        checkpoint_path: Optional[str] = None,
        device: str = "auto",
        sequence_length: int = 16,
    ) -> None:
        super().__init__(
            class_labels=("NonFight", "Fight"),
            anomaly_classes=("Fight",),
        )
        self.checkpoint_path = checkpoint_path or Config.R3D_CHECKPOINT_PATH
        self.device = device
        self.sequence_length = sequence_length
        self._predictor: Optional[Any] = None
        self._load()

    def _load(self) -> None:
        if not os.path.isfile(self.checkpoint_path):
            self.load_error = (
                f"R3D-18 checkpoint not found at {self.checkpoint_path}. "
                "Provide a .pt checkpoint generated by backend/train_r3d.py."
            )
            self.is_trained = False
            return
        try:
            repo_root = str(Path(__file__).resolve().parents[2])
            if repo_root not in sys.path:
                sys.path.insert(0, repo_root)
            from backend.r3d_inference import R3DPredictor

            self._predictor = R3DPredictor(Path(self.checkpoint_path), device=self.device)
            self.is_trained = True
            self.load_error = None
            logger.info("R3D-18 checkpoint loaded from %s", self.checkpoint_path)
        except Exception as exc:
            self._predictor = None
            self.is_trained = False
            self.load_error = f"Failed to load R3D-18 checkpoint: {exc}"
            logger.warning(self.load_error)

    def preprocess(self, frames_bgr: List[np.ndarray]):
        import torch

        sampled = _sample_or_pad_frames(frames_bgr, self.sequence_length)
        resized = [
            cv2.cvtColor(cv2.resize(f, (R3D_RESIZE_SIZE, R3D_RESIZE_SIZE)), cv2.COLOR_BGR2RGB)
            for f in sampled
        ]
        clip = np.stack(resized, axis=0)  # (T, 128, 128, 3)
        top = (R3D_RESIZE_SIZE - R3D_IMG_SIZE) // 2
        left = (R3D_RESIZE_SIZE - R3D_IMG_SIZE) // 2
        clip = clip[:, top:top + R3D_IMG_SIZE, left:left + R3D_IMG_SIZE]
        clip = clip.astype(np.float32) / 255.0
        clip = (clip - R3D_MEAN) / R3D_STD
        tensor_np = np.ascontiguousarray(clip.transpose(3, 0, 1, 2))[None]  # (1, 3, T, 112, 112)
        return torch.from_numpy(tensor_np).float()

    def predict_clip(self, frames_bgr: List[np.ndarray]) -> Dict[str, Any]:
        if not self.is_trained or self._predictor is None:
            raise ModelNotReadyError(self.load_error or "R3D-18 checkpoint is not loaded.")

        clip_tensor = self.preprocess(frames_bgr)
        pred = self._predictor.predict(clip_tensor)[0]
        return self._format_result(pred["probabilities"])


class TwoStreamAdapter(BaseModelAdapter):
    """
    Adapter for Premswaroop's Two-Stream ResNet18 model (RGB + Farneback Optical Flow).

    Matches the contract inspected on origin/prem:
        - Requires rgb_model.pth, flow_model.pth, model_config.pth in models_dir.
        - Splits input clip into 3 temporal segments of 6 frames.
        - RGB input: (3, 3, image_size, image_size) float32 [0, 1].
        - Flow input: (3, 10, image_size, image_size) float32 clipped to [-20, 20] / 20.0.
        - Late fusion via fusion_weights[0] * rgb_probs + fusion_weights[1] * flow_probs.
    """

    mode = "two_stream"
    name = "Two-Stream ResNet18 (Premswaroop RGB + Optical Flow)"

    def __init__(
        self,
        models_dir: Optional[str] = None,
        device: str = "auto",
    ) -> None:
        super().__init__(
            class_labels=("NonFight", "Fight"),
            anomaly_classes=("Fight",),
        )
        self.models_dir = models_dir or Config.TWO_STREAM_MODELS_DIR
        self.requested_device = device
        self._rgb_model: Optional[Any] = None
        self._flow_model: Optional[Any] = None
        self._model_config: Optional[Dict[str, Any]] = None
        self._device: Optional[Any] = None
        self._load()

    @staticmethod
    def _build_resnet18(input_channels: int, num_classes: int):
        import torch.nn as nn
        from torchvision import models

        model = models.resnet18(weights=None)
        if input_channels != 3:
            model.conv1 = nn.Conv2d(
                input_channels, 64, kernel_size=7, stride=2, padding=3, bias=False
            )
        model.fc = nn.Linear(512, num_classes)
        return model

    def _load(self) -> None:
        rgb_path = os.path.join(self.models_dir, "rgb_model.pth")
        flow_path = os.path.join(self.models_dir, "flow_model.pth")
        cfg_path = os.path.join(self.models_dir, "model_config.pth")
        missing = [p for p in (rgb_path, flow_path, cfg_path) if not os.path.isfile(p)]
        if missing:
            self.load_error = (
                "Two-Stream weights unavailable. Missing required files: "
                + ", ".join(os.path.basename(p) for p in missing)
            )
            self.is_trained = False
            return

        try:
            import torch

            if self.requested_device == "auto":
                device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            else:
                device = torch.device(self.requested_device)

            cfg = torch.load(cfg_path, map_location="cpu", weights_only=True)
            classes = list(cfg["classes"])
            flow_channels = int(cfg["flow_channels"])
            num_classes = len(classes)

            rgb_model = self._build_resnet18(3, num_classes)
            flow_model = self._build_resnet18(flow_channels, num_classes)
            rgb_model.load_state_dict(torch.load(rgb_path, map_location=device, weights_only=True), strict=True)
            flow_model.load_state_dict(torch.load(flow_path, map_location=device, weights_only=True), strict=True)

            self._rgb_model = rgb_model.to(device).eval()
            self._flow_model = flow_model.to(device).eval()
            self._model_config = cfg
            self._device = device
            self.class_labels = classes
            self.anomaly_classes = {c for c in classes if c.lower() not in ("nonfight", "normal", "normal activity")}
            self.is_trained = True
            self.load_error = None
            logger.info("Two-Stream models loaded from %s", self.models_dir)
        except Exception as exc:
            self._rgb_model = None
            self._flow_model = None
            self._model_config = None
            self.is_trained = False
            self.load_error = f"Failed to load Two-Stream models: {exc}"
            logger.warning(self.load_error)

    def preprocess(self, frames_bgr: List[np.ndarray]) -> Tuple[Any, Any]:
        import torch

        if len(frames_bgr) < 7:
            frames_bgr = _sample_or_pad_frames(frames_bgr, 16)

        image_size = int((self._model_config or {}).get("image_size", 112))
        flow_channels = int((self._model_config or {}).get("flow_channels", 10))
        if flow_channels != 10:
            raise ValueError(f"Expected 10 flow channels for TwoStreamAdapter, got {flow_channels}")

        resized = [cv2.resize(frame, (image_size, image_size)) for frame in frames_bgr]
        starts = np.linspace(0, len(resized) - 6, 3).astype(int)
        segments = [resized[s:s + 6] for s in starts]

        rgb_samples = []
        flow_samples = []
        for segment in segments:
            rgb_frame = cv2.cvtColor(segment[2], cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            rgb_samples.append(np.transpose(rgb_frame, (2, 0, 1)))

            grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in segment]
            channels = []
            for i in range(5):
                flow = cv2.calcOpticalFlowFarneback(
                    grays[i], grays[i + 1], None, 0.5, 3, 15, 3, 5, 1.2, 0
                )
                channels.append(np.clip(flow[:, :, 0], -20, 20) / 20.0)
                channels.append(np.clip(flow[:, :, 1], -20, 20) / 20.0)
            flow_samples.append(np.stack(channels, axis=0).astype(np.float32))

        rgb_tensor = torch.from_numpy(np.stack(rgb_samples, axis=0)).float()
        flow_tensor = torch.from_numpy(np.stack(flow_samples, axis=0)).float()
        return rgb_tensor, flow_tensor

    def predict_clip(self, frames_bgr: List[np.ndarray]) -> Dict[str, Any]:
        if not self.is_trained or self._rgb_model is None or self._flow_model is None or self._model_config is None:
            raise ModelNotReadyError(self.load_error or "Two-Stream models are not loaded.")

        import torch

        rgb_tensor, flow_tensor = self.preprocess(frames_bgr)
        with torch.no_grad():
            rgb_probs = torch.softmax(self._rgb_model(rgb_tensor.to(self._device)), dim=1)
            flow_probs = torch.softmax(self._flow_model(flow_tensor.to(self._device)), dim=1)
            weights = self._model_config.get("fusion_weights", [0.5, 0.5])
            rgb_mean = rgb_probs.mean(dim=0)
            flow_mean = flow_probs.mean(dim=0)
            fused = (weights[0] * rgb_mean + weights[1] * flow_mean).cpu().tolist()

        probs = {lbl: float(p) for lbl, p in zip(self.class_labels, fused)}
        result = self._format_result(probs)
        # Per-stream evidence for live diagnostics; does not affect the fused decision.
        result["stream_probabilities"] = {
            "rgb": {lbl: round(float(p), 4) for lbl, p in zip(self.class_labels, rgb_mean)},
            "flow": {lbl: round(float(p), 4) for lbl, p in zip(self.class_labels, flow_mean)},
        }
        result["fusion_weights"] = [float(weights[0]), float(weights[1])]
        return result


def create_model_adapter(
    mode: Optional[str] = None,
    *,
    dummy_scenario: Optional[str] = None,
    scripted_predictions: Optional[Sequence[Tuple[str, float]]] = None,
) -> BaseModelAdapter:
    """Factory to instantiate the configured model adapter."""
    selected = (mode or Config.MODEL_MODE or "dummy").strip().lower()

    if selected == "dummy":
        return DummyClassifierAdapter(
            class_labels=Config.CLASS_LABELS,
            anomaly_classes=Config.ANOMALY_CLASSES,
            scenario=dummy_scenario or Config.DUMMY_SCENARIO,
            scripted_predictions=scripted_predictions,
            sequence_length=Config.SEQUENCE_LENGTH,
            image_size=Config.IMAGE_SIZE,
        )
    if selected == "convlstm":
        return ConvLSTMAdapter(
            model_path=Config.MODEL_PATH,
            sequence_length=Config.SEQUENCE_LENGTH,
            image_size=Config.IMAGE_SIZE,
            class_labels=Config.CLASS_LABELS,
            anomaly_classes=Config.ANOMALY_CLASSES,
        )
    if selected == "r3d18":
        return R3D18Adapter(
            checkpoint_path=Config.R3D_CHECKPOINT_PATH,
            device=Config.MODEL_DEVICE,
            sequence_length=Config.SEQUENCE_LENGTH,
        )
    if selected == "two_stream":
        return TwoStreamAdapter(
            models_dir=Config.TWO_STREAM_MODELS_DIR,
            device=Config.MODEL_DEVICE,
        )
    raise ValueError(
        f"Unsupported MODEL_MODE '{selected}'. Expected one of: dummy, convlstm, r3d18, two_stream."
    )
