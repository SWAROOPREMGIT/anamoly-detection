
import os

from backend.models.two_stream_model import (
    load_two_stream_models,
    predict_two_stream,
)
from backend.services.two_stream_processor import (
    preprocess_rgb_video,
    preprocess_flow_video,
)

models_dir = os.path.join(
    os.path.dirname(__file__),
    "backend",
    "models"
)

# Load trained models
load_two_stream_models(models_dir)

video_path = input("Enter the full path of a test video: ").strip().strip('"')

try:
    # Preprocess video
    rgb = preprocess_rgb_video(video_path)
    flow = preprocess_flow_video(video_path)

    print("\nPreprocessing successful!")
    print("RGB shape:", tuple(rgb.shape))
    print("Flow shape:", tuple(flow.shape))

    # Run model inference
    probabilities = predict_two_stream(rgb, flow)

    # Average predictions across the three samples
    probabilities = probabilities.mean(dim=0).cpu().numpy()

    classes = ["NonFight", "Fight"]

    print("\nTwo-Stream Prediction:")
    for index, label in enumerate(classes):
        print(f"{label}: {probabilities[index] * 100:.2f}%")

    predicted_class = classes[probabilities.argmax()]
    confidence = probabilities.max() * 100

    print("\nPredicted class:", predicted_class)
    print(f"Confidence: {confidence:.2f}%")

except Exception as e:
    print("\nTest failed:", e)
