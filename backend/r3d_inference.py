"""Batch inference for preprocessed offline RGB clips."""

from pathlib import Path

import torch

from .models.r3d_model import (CLASS_NAMES, ModelConfig, build_model, class_probabilities,
                              predicted_indices)
from .r3d_checkpoint import read_checkpoint
from .r3d_data import validate_preprocessed_batch
from .r3d_runtime import place_model


class R3DPredictor:
    def __init__(self, checkpoint: str | Path, device: str = "auto"):
        self.path = Path(checkpoint).expanduser()
        payload = read_checkpoint(self.path)
        self.checkpoint_id = payload["checkpoint_id"]
        self.run_id = payload.get("run_id")
        self.source = payload["source"]
        self.epoch = payload["epoch"]
        self.model_config = payload["model_config"]
        self.preprocessing = payload["preprocessing"]
        self.dataset_audit = payload.get("dataset_audit", {})
        self.seed = payload.get("training_config", {}).get("seed")
        self.history = payload.get("history", [])
        self.model = build_model(ModelConfig(**self.model_config), load_pretrained=False)
        try:
            self.model.load_state_dict(payload["model_state"], strict=True)
        except RuntimeError as exc:
            raise ValueError(f"Checkpoint weights do not match its R3D-18 configuration: {exc}") from exc
        del payload
        self.model.requires_grad_(False).eval()
        self.device = place_model(self.model, device)

    @torch.inference_mode()
    def probabilities(self, clips: torch.Tensor) -> torch.Tensor:
        """Return (B, 2) CPU probabilities in NonFight, Fight order."""
        if isinstance(clips, torch.Tensor) and clips.ndim == 4:
            clips = clips.unsqueeze(0)
        validate_preprocessed_batch(clips)
        probabilities = class_probabilities(self.model(clips.to(self.device))).cpu()
        if not torch.isfinite(probabilities).all().item():
            raise RuntimeError("R3D-18 produced non-finite probabilities")
        return probabilities

    def predict(self, clips: torch.Tensor) -> list[dict]:
        """Return one class index, label and probability dictionary per clip."""
        probabilities = self.probabilities(clips)
        return [{"class_index": index, "label": CLASS_NAMES[index], "probability": row[index],
                 "probabilities": dict(zip(CLASS_NAMES, row))}
                for index, row in zip(predicted_indices(probabilities).tolist(), probabilities.tolist())]
