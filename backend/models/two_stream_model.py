"""
Two-Stream PyTorch Model
Loads RGB and Optical Flow ResNet18 models
and combines their predictions.
"""

import os
import logging

import torch
import torch.nn as nn
from torchvision import models

logger = logging.getLogger(__name__)

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

RGB_MODEL = None
FLOW_MODEL = None
MODEL_CONFIG = None


def build_resnet18(input_channels=3, num_classes=2):
    """Build a ResNet18 model."""

    model = models.resnet18(weights=None)

    if input_channels != 3:
        model.conv1 = nn.Conv2d(
            input_channels,
            64,
            kernel_size=7,
            stride=2,
            padding=3,
            bias=False
        )

    model.fc = nn.Linear(512, num_classes)

    return model


def load_two_stream_models(models_dir):
    """
    Load RGB and Optical Flow model weights.
    """

    global RGB_MODEL, FLOW_MODEL, MODEL_CONFIG

    rgb_path = os.path.join(models_dir, "rgb_model.pth")
    flow_path = os.path.join(models_dir, "flow_model.pth")
    config_path = os.path.join(models_dir, "model_config.pth")

    try:
        for path in (rgb_path, flow_path, config_path):
            if not os.path.isfile(path):
                raise FileNotFoundError(
                    f"Missing model file: {path}"
                )

        config = torch.load(
            config_path,
            map_location="cpu",
            weights_only=True
        )

        num_classes = len(config["classes"])
        flow_channels = config["flow_channels"]

        rgb_model = build_resnet18(
            input_channels=3,
            num_classes=num_classes
        )

        flow_model = build_resnet18(
            input_channels=flow_channels,
            num_classes=num_classes
        )

        rgb_state = torch.load(
            rgb_path,
            map_location=DEVICE,
            weights_only=True
        )

        flow_state = torch.load(
            flow_path,
            map_location=DEVICE,
            weights_only=True
        )

        rgb_model.load_state_dict(
            rgb_state,
            strict=True
        )

        flow_model.load_state_dict(
            flow_state,
            strict=True
        )

        RGB_MODEL = rgb_model.to(DEVICE).eval()
        FLOW_MODEL = flow_model.to(DEVICE).eval()
        MODEL_CONFIG = config

        logger.info(
            "RGB and Flow models loaded successfully."
        )

        return {
            "loaded": True,
            "device": str(DEVICE),
            "image_size": config["image_size"],
            "flow_channels": flow_channels,
            "classes": config["classes"]
        }

    except Exception:
        RGB_MODEL = None
        FLOW_MODEL = None
        MODEL_CONFIG = None

        logger.exception(
            "Failed to load two-stream models."
        )

        raise


def predict_two_stream(rgb_tensor, flow_tensor):
    """
    Combine RGB and Flow model predictions.

    Inputs must use the correct training-time preprocessing.
    """

    if RGB_MODEL is None or FLOW_MODEL is None:
        raise RuntimeError(
            "Two-stream models are not loaded."
        )

    if rgb_tensor.shape[0] != flow_tensor.shape[0]:
        raise ValueError(
            "RGB and Flow batch sizes must match."
        )

    if rgb_tensor.shape[1] != 3:
        raise ValueError(
            "RGB input must have 3 channels."
        )

    if flow_tensor.shape[1] != MODEL_CONFIG["flow_channels"]:
        raise ValueError(
            "Incorrect Flow input channel count."
        )

    with torch.no_grad():

        rgb_output = RGB_MODEL(
            rgb_tensor.to(DEVICE)
        )

        flow_output = FLOW_MODEL(
            flow_tensor.to(DEVICE)
        )

        weights = MODEL_CONFIG["fusion_weights"]

        rgb_probabilities = torch.softmax(
            rgb_output, dim=1
        )

        flow_probabilities = torch.softmax(
            flow_output, dim=1
        )

        fused_probabilities = (
            weights[0] * rgb_probabilities
            + weights[1] * flow_probabilities
        )

    return fused_probabilities