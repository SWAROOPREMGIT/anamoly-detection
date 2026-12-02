"""Shared settings. ALL teammates import from here so training and live
inference use exactly the same preprocessing."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Dataset location. Override with:  set RWF_DIR=path   (Windows)  /  export RWF_DIR=path (Linux)
DATA_DIR = Path(os.environ.get("RWF_DIR", ROOT / "data" / "RWF-2000"))
FLOW_DIR = ROOT / "data" / "flow_cache"
RESULTS_DIR = ROOT / "results"

# Clip settings (agree these with Abhijith before changing!)
NUM_FRAMES = 16      # frames per clip
RESIZE_SIZE = 128    # every frame is resized to RESIZE x RESIZE first
IMG_SIZE = 112       # then cropped to IMG x IMG (random crop = train, center crop = val/live)

# Kinetics-400 statistics (used by torchvision's pretrained R3D-18 / video models)
MEAN = (0.43216, 0.394666, 0.37645)
STD = (0.22803, 0.22145, 0.216989)

CLASS_TO_IDX = {"NonFight": 0, "Fight": 1}
IDX_TO_CLASS = {v: k for k, v in CLASS_TO_IDX.items()}
VIDEO_EXTS = (".avi", ".mp4", ".mov", ".mkv")

# Optical flow is clipped to this range and divided by it -> values in [-1, 1]
FLOW_CLIP = 20.0
