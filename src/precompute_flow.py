import cv2
import numpy as np
from pathlib import Path
from tqdm import tqdm
from preprocess import read_video, NUM_FRAMES, SIZE

def compute_flow_clip(frames, num=NUM_FRAMES, size=SIZE):
    n = len(frames)
    idx = np.linspace(0, n - 1, num).astype(int)
    flows = []
    for i in idx:
        a = cv2.cvtColor(cv2.resize(frames[i], (size, size)), cv2.COLOR_RGB2GRAY)
        b = cv2.cvtColor(cv2.resize(frames[min(i + 1, n - 1)], (size, size)), cv2.COLOR_RGB2GRAY)
        flows.append(cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 15, 3, 5, 1.2, 0))
    flow = np.clip(np.stack(flows), -20, 20) / 20.0
    return flow.transpose(3, 0, 1, 2).astype(np.float16)

if __name__ == "__main__":
    root = Path(r"C:\datasets\RWF-2000")
    for split in ["train", "val"]:
        for cls in ["Fight", "NonFight"]:
            out_dir = root / "flow_cache" / split / cls
            out_dir.mkdir(parents=True, exist_ok=True)
            for p in tqdm(sorted((root / split / cls).glob("*")), desc=f"{split}/{cls}"):
                out = out_dir / (p.stem + ".npy")
                if out.exists() or p.suffix.lower() not in {".avi", ".mp4"}:
                    continue
                np.save(out, compute_flow_clip(read_video(str(p))))