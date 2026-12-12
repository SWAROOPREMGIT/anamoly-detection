import cv2
import numpy as np
from pathlib import Path
from tqdm import tqdm
from preprocess import read_video

SEGMENTS = 3
PAIRS = 5
SIZE = 112

def segment_starts(n, segments=SEGMENTS, pairs=PAIRS):
    seg = n / segments
    starts = [int(seg * k + seg / 2 - pairs / 2) for k in range(segments)]
    return [min(max(s, 0), max(n - pairs - 1, 0)) for s in starts]

def compute_flow_stack(frames, segments=SEGMENTS, pairs=PAIRS, size=SIZE):
    n = len(frames)
    gray = [cv2.cvtColor(cv2.resize(f, (size, size)), cv2.COLOR_RGB2GRAY) for f in frames]
    out = []
    for s in segment_starts(n, segments, pairs):
        chans = []
        for j in range(pairs):
            a = gray[min(s + j, n - 1)]
            b = gray[min(s + j + 1, n - 1)]
            flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            chans.append(np.clip(flow, -20, 20) / 20.0)
        out.append(np.concatenate(chans, axis=2).transpose(2, 0, 1))
    return np.stack(out).astype(np.float16)

if __name__ == "__main__":
    root = Path(r"C:\datasets\RWF-2000")
    for split in ["train", "val"]:
        for cls in ["Fight", "NonFight"]:
            out_dir = root / "flow_stack_cache" / split / cls
            out_dir.mkdir(parents=True, exist_ok=True)
            for p in tqdm(sorted((root / split / cls).glob("*")), desc=f"{split}/{cls}"):
                out = out_dir / (p.stem + ".npy")
                if out.exists() or p.suffix.lower() not in {".avi", ".mp4"}:
                    continue
                np.save(out, compute_flow_stack(read_video(str(p))))