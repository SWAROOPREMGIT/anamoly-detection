"""STEP 6: PyTorch datasets.

RWFDataset      -> returns (rgb_clip, label)            for Abhijith (3D CNN)
RWFFlowDataset  -> returns (rgb_clip, flow_clip, label) for Premswaroop (two-stream)

rgb_clip  : float tensor (3, T, H, W)
flow_clip : float tensor (2, T, H, W)   (needs flow cache from flow.py)
label     : 1 = Fight, 0 = NonFight
"""
import random

import numpy as np
import torch
from torch.utils.data import Dataset, DataLoader

from config import (DATA_DIR, FLOW_DIR, CLASS_TO_IDX, VIDEO_EXTS,
                    IMG_SIZE, FLOW_CLIP)
from preprocess import sample_frames, center_crop, normalize


def list_videos(split, data_dir=DATA_DIR):
    """Return list of (path, label) for split in {'train','val'}."""
    items = []
    for cls, label in CLASS_TO_IDX.items():
        folder = data_dir / split / cls
        if not folder.exists():
            raise FileNotFoundError(f"Missing folder: {folder}")
        for p in sorted(folder.iterdir()):
            if p.suffix.lower() in VIDEO_EXTS:
                items.append((p, label))
    return items


def _random_crop_params(h, w, size=IMG_SIZE):
    return random.randint(0, h - size), random.randint(0, w - size)


def _brightness(clip):
    """clip uint8 (T,H,W,3): same brightness/contrast change for every frame."""
    alpha = random.uniform(0.8, 1.2)   # contrast
    beta = random.uniform(-20, 20)     # brightness
    return np.clip(clip.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)


class RWFDataset(Dataset):
    def __init__(self, split="train", augment=None, data_dir=DATA_DIR):
        self.items = list_videos(split, data_dir)
        self.augment = (split == "train") if augment is None else augment

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        path, label = self.items[i]
        clip = sample_frames(path)                       # (T, 128, 128, 3) uint8
        if self.augment:
            t, h, w, _ = clip.shape
            top, left = _random_crop_params(h, w)
            clip = clip[:, top:top + IMG_SIZE, left:left + IMG_SIZE]
            if random.random() < 0.5:
                clip = clip[:, :, ::-1]                  # horizontal flip
            clip = _brightness(np.ascontiguousarray(clip))
        else:
            clip = center_crop(clip)
        return torch.from_numpy(normalize(clip)), torch.tensor(label, dtype=torch.long)


class RWFFlowDataset(Dataset):
    """RGB + cached optical flow. Run flow.py first."""

    def __init__(self, split="train", augment=None, data_dir=DATA_DIR, flow_dir=FLOW_DIR):
        self.items = list_videos(split, data_dir)
        self.split, self.flow_dir = split, flow_dir
        self.augment = (split == "train") if augment is None else augment

    def __len__(self):
        return len(self.items)

    def _flow_path(self, path):
        cls = path.parent.name
        return self.flow_dir / self.split / cls / (path.stem + ".npy")

    def __getitem__(self, i):
        path, label = self.items[i]
        clip = sample_frames(path)                                    # (T,128,128,3)
        flow = np.load(self._flow_path(path)).astype(np.float32)      # (T,128,128,2)
        flow = np.clip(flow, -FLOW_CLIP, FLOW_CLIP) / FLOW_CLIP

        t, h, w, _ = clip.shape
        if self.augment:
            top, left = _random_crop_params(h, w)
        else:
            top, left = (h - IMG_SIZE) // 2, (w - IMG_SIZE) // 2
        clip = clip[:, top:top + IMG_SIZE, left:left + IMG_SIZE]
        flow = flow[:, top:top + IMG_SIZE, left:left + IMG_SIZE]

        if self.augment:
            if random.random() < 0.5:
                clip = clip[:, :, ::-1]
                flow = flow[:, :, ::-1].copy()
                flow[..., 0] *= -1                    # flipping horizontally reverses x motion
            clip = _brightness(np.ascontiguousarray(clip))

        rgb = torch.from_numpy(normalize(np.ascontiguousarray(clip)))
        flow = torch.from_numpy(np.ascontiguousarray(flow.transpose(3, 0, 1, 2)))  # (2,T,H,W)
        return rgb, flow, torch.tensor(label, dtype=torch.long)


def get_loaders(batch_size=8, num_workers=2, flow=False):
    """Convenience: returns (train_loader, val_loader)."""
    cls = RWFFlowDataset if flow else RWFDataset
    train = DataLoader(cls("train"), batch_size=batch_size, shuffle=True,
                       num_workers=num_workers, drop_last=True)
    val = DataLoader(cls("val"), batch_size=batch_size, shuffle=False,
                     num_workers=num_workers)
    return train, val
