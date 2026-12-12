
"""
Compare RGB and Optical Flow predictions on
10 correctly classified validation videos.
"""

from pathlib import Path

import torch

from backend.config import Config
from backend.models import two_stream_model
from backend.models.two_stream_model import load_two_stream_models
from backend.services.two_stream_processor import (
    preprocess_rgb_video,
    preprocess_flow_video,
)

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "backend" / "samples" / "validation_50"

CORRECTLY_CLASSIFIED = {
    "2qFnVnnZ_0.avi": "NonFight",
    "66U2c3YMjOI_1.avi": "NonFight",
    "8tWVjrUW_0.avi": "NonFight",
    "CrBTbDcb_0.avi": "NonFight",
    "jpYrguiW_0.avi": "NonFight",
    "0Ow4cotKOuw_0.avi": "Fight",
    "1MVS2QPWbHc_1.avi": "Fight",
    "39BFeYnbu-I_8.avi": "Fight",
    "83d-16REC40_0.avi": "Fight",
    "Wq0BuA8GM84_0.avi": "Fight",
}

CLASSES = ["NonFight", "Fight"]


def describe(probabilities):
    values = (
        probabilities.detach()
        .cpu()
        .mean(dim=0)
        .tolist()
    )

    prediction = CLASSES[
        max(range(len(values)), key=values.__getitem__)
    ]

    return prediction, values


def main():
    print("Loading Two-Stream models...")

    load_two_stream_models(
        Config.TWO_STREAM_MODELS_DIR
    )

    rgb_model = two_stream_model.RGB_MODEL
    flow_model = two_stream_model.FLOW_MODEL

    weights = two_stream_model.MODEL_CONFIG[
        "fusion_weights"
    ]

    print("\nCorrectly Classified Videos Diagnostic")
    print("=" * 90)

    for index, (filename, actual) in enumerate(
        CORRECTLY_CLASSIFIED.items(), start=1
    ):

        matches = list(DATASET.rglob(filename))

        if not matches:
            print(f"[{index}/10] NOT FOUND: {filename}")
            continue

        video_path = str(matches[0])

        try:
            rgb_tensor = preprocess_rgb_video(video_path)
            flow_tensor = preprocess_flow_video(video_path)

            with torch.no_grad():

                rgb_output = torch.softmax(
                    rgb_model(rgb_tensor),
                    dim=1
                )

                flow_output = torch.softmax(
                    flow_model(flow_tensor),
                    dim=1
                )

                fused_output = (
                    weights[0] * rgb_output
                    + weights[1] * flow_output
                )

            rgb_label, rgb_values = describe(rgb_output)
            flow_label, flow_values = describe(flow_output)
            fused_label, fused_values = describe(fused_output)

            print(f"\n[{index}/10] {filename}")
            print(f"Actual:       {actual}")

            print(
                f"RGB:          {rgb_label:8s} "
                f"NonFight={rgb_values[0]:.4f} "
                f"Fight={rgb_values[1]:.4f}"
            )

            print(
                f"Optical Flow: {flow_label:8s} "
                f"NonFight={flow_values[0]:.4f} "
                f"Fight={flow_values[1]:.4f}"
            )

            print(
                f"Fused:        {fused_label:8s} "
                f"NonFight={fused_values[0]:.4f} "
                f"Fight={fused_values[1]:.4f}"
            )

        except Exception as exc:
            print(f"\n[{index}/10] ERROR: {filename}: {exc}")

    print("\nDiagnostic completed.")


if __name__ == "__main__":
    main()
