"""Sanity check: loads one batch from each dataset and prints shapes.
python src/test_pipeline.py"""
import torch

from dataset import RWFDataset, RWFFlowDataset, get_loaders
from config import NUM_FRAMES, IMG_SIZE

train_loader, val_loader = get_loaders(batch_size=4, num_workers=0)
x, y = next(iter(train_loader))
print("RGB batch :", tuple(x.shape), "(expect (4, 3, %d, %d, %d))" % (NUM_FRAMES, IMG_SIZE, IMG_SIZE))
print("Labels    :", y.tolist())
print("Value range:", round(x.min().item(), 2), "to", round(x.max().item(), 2))

try:
    ftrain, _ = get_loaders(batch_size=4, num_workers=0, flow=True)
    rgb, flow, y = next(iter(ftrain))
    print("Flow batch:", tuple(flow.shape), "(expect (4, 2, %d, %d, %d))" % (NUM_FRAMES, IMG_SIZE, IMG_SIZE))
except FileNotFoundError as e:
    print("Flow cache not found yet -> run python src/flow.py first.", e)

print("OK: data pipeline works.")
