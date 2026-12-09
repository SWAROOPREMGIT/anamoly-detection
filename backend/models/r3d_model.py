"""Binary torchvision R3D-18 for offline RGB clip classification."""

from dataclasses import dataclass

import torch
from torch import nn
from torchvision.models.video import R3D_18_Weights, r3d_18


ARCHITECTURE = "r3d_18"
KINETICS_WEIGHTS = R3D_18_Weights.KINETICS400_V1
CLASS_NAMES = ("NonFight", "Fight")
CLASS_TO_IDX = {name: index for index, name in enumerate(CLASS_NAMES)}
CLIP_SHAPE = (3, 16, 112, 112)
STAGES = ("head", "layer4", "all")


@dataclass(frozen=True)
class ModelConfig:
    pretrained: bool = True
    dropout: float = 0.3
    hidden_features: int = 0

    def __post_init__(self):
        if type(self.pretrained) is not bool:
            raise ValueError("pretrained must be a boolean")
        if type(self.dropout) not in (int, float) or not 0 <= self.dropout < 1:
            raise ValueError("dropout must be in [0, 1)")
        if type(self.hidden_features) is not int or self.hidden_features < 0:
            raise ValueError("hidden_features must be a nonnegative integer")


def validate_batch(clips: torch.Tensor) -> None:
    """Check the (B, C, T, H, W) shape and float32 dtype without syncing the device."""
    if not isinstance(clips, torch.Tensor):
        raise TypeError("Expected a torch.Tensor of preprocessed RGB clips")
    if clips.ndim != 5 or clips.shape[0] == 0 or tuple(clips.shape[1:]) != CLIP_SHAPE:
        raise ValueError(f"Expected a nonempty batch shaped (B, {', '.join(map(str, CLIP_SHAPE))}); got {tuple(clips.shape)}")
    if clips.dtype != torch.float32 or clips.layout != torch.strided:
        raise TypeError("Expected a dense float32 tensor of normalized RGB values")


class R3DClassifier(nn.Module):
    def __init__(self, config: ModelConfig, *, load_pretrained: bool):
        super().__init__()
        self.config = config
        weights = KINETICS_WEIGHTS if config.pretrained and load_pretrained else None
        self.network = r3d_18(weights=weights)
        features = self.network.fc.in_features
        layers = []
        if config.hidden_features:
            layers.extend([nn.Linear(features, config.hidden_features), nn.ReLU()])
            features = config.hidden_features
        layers.extend([nn.Dropout(config.dropout), nn.Linear(features, len(CLASS_NAMES))])
        self.network.fc = nn.Sequential(*layers)
        self.stage = "all"

    def set_stage(self, stage: str) -> None:
        """Train the classifier, the classifier and last block, or the entire model."""
        if stage not in STAGES:
            raise ValueError(f"Fine-tuning stage must be one of {STAGES}")
        self.stage = stage
        for name, block in self.network.named_children():
            block.requires_grad_(self._is_trainable(name))
        self.train(self.training)

    def _is_trainable(self, block: str) -> bool:
        return block == "fc" or self.stage == "all" or (self.stage == "layer4" and block == "layer4")

    def train(self, mode: bool = True):
        super().train(mode)
        if mode:
            for name, block in self.network.named_children():
                if not self._is_trainable(name):
                    block.eval()
        return self

    def forward(self, clips: torch.Tensor) -> torch.Tensor:
        validate_batch(clips)
        logits = self.network(clips)
        if logits.shape != (clips.shape[0], len(CLASS_NAMES)) or not logits.is_floating_point():
            raise RuntimeError(f"R3D-18 returned unexpected logits of shape {tuple(logits.shape)}")
        return logits


def build_model(config: ModelConfig = ModelConfig(), *, stage: str = "all", load_pretrained: bool = True):
    """Initialize weights for a new run or construct the topology for a checkpoint."""
    model = R3DClassifier(config, load_pretrained=load_pretrained)
    model.set_stage(stage)
    return model


def count_parameters(model: nn.Module) -> dict[str, int]:
    return {
        "total": sum(parameter.numel() for parameter in model.parameters()),
        "trainable": sum(parameter.numel() for parameter in model.parameters() if parameter.requires_grad),
    }


def class_probabilities(logits: torch.Tensor) -> torch.Tensor:
    return logits.float().softmax(dim=1)


def predicted_indices(probabilities: torch.Tensor) -> torch.Tensor:
    # Match the shared evaluator's threshold and its exact-tie behavior.
    return (probabilities[:, CLASS_TO_IDX["Fight"]] >= 0.5).long()
