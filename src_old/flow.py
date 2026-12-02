"""STEP 7: Compute and cache dense optical flow (Farneback) for every clip.

For each of the NUM_FRAMES sampled frames i, flow is computed between native frame i
and native frame i+1 (so it measures real motion, not a jump across 0.3 s).
Saved as float16 array (T, 128, 128, 2) in data/flow_cache/<split>/<class>/<name>.npy

Run once:  python src/flow.py        (slow! leave it running; it skips finished files)
Quick test: python src/flow.py --limit 5
"""
import argparse

import cv2
import numpy as np
from tqdm import tqdm

from config import DATA_DIR, FLOW_DIR, RESIZE_SIZE, VIDEO_EXTS
from preprocess import read_video_frames, sample_indices


def flow_for_video(path):
    frames = read_video_frames(path)
    if len(frames) < 2:
        raise ValueError(f"Too few frames: {path}")
    gray = [cv2.cvtColor(cv2.resize(f, (RESIZE_SIZE, RESIZE_SIZE)), cv2.COLOR_BGR2GRAY)
            for f in frames]
    out = []
    for i in sample_indices(len(gray)):
        j = min(i + 1, len(gray) - 1)
        i = j - 1 if i == j else i
        f = cv2.calcOpticalFlowFarneback(gray[i], gray[j], None,
                                         0.5, 3, 15, 3, 5, 1.2, 0)
        out.append(f)
    return np.stack(out).astype(np.float16)


def main(limit=None):
    done = 0
    for split in ("train", "val"):
        for cls in ("Fight", "NonFight"):
            folder = DATA_DIR / split / cls
            if not folder.exists():
                continue
            videos = [p for p in sorted(folder.iterdir()) if p.suffix.lower() in VIDEO_EXTS]
            out_dir = FLOW_DIR / split / cls
            out_dir.mkdir(parents=True, exist_ok=True)
            for p in tqdm(videos, desc=f"{split}/{cls}"):
                if limit is not None and done >= limit:
                    return
                out = out_dir / (p.stem + ".npy")
                if out.exists():
                    continue
                try:
                    np.save(out, flow_for_video(p))
                except Exception as e:
                    print(f"[SKIP] {p.name}: {e}")
                done += 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="only process N videos (for testing)")
    main(ap.parse_args().limit)
