"""Creates a tiny FAKE dataset (moving squares) so you can test the whole pipeline
before the real RWF-2000 download finishes.   python src/make_dummy_data.py
Creates: data/RWF-2000_dummy/{train,val}/{Fight,NonFight}/*.avi
Then run with:  set RWF_DIR=data\\RWF-2000_dummy   (Windows)  /  export RWF_DIR=data/RWF-2000_dummy"""
import cv2
import numpy as np

from config import ROOT

OUT = ROOT / "data" / "RWF-2000_dummy"


def make_clip(path, fast, n_frames=60, w=320, h=240, seed=0):
    rng = np.random.default_rng(seed)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (w, h))
    x, y = rng.integers(40, 200), rng.integers(40, 160)
    speed = 14 if fast else 2
    for _ in range(n_frames):
        frame = np.full((h, w, 3), 60, np.uint8)
        x = int((x + rng.integers(-speed, speed + 1)) % (w - 40))
        y = int((y + rng.integers(-speed, speed + 1)) % (h - 40))
        cv2.rectangle(frame, (x, y), (x + 40, y + 40), (200, 80, 80), -1)
        writer.write(frame)
    writer.release()


def main():
    seed = 0
    for split, n in (("train", 8), ("val", 4)):
        for cls in ("Fight", "NonFight"):
            d = OUT / split / cls
            d.mkdir(parents=True, exist_ok=True)
            for i in range(n):
                make_clip(d / f"{cls}_{i}.avi", fast=(cls == "Fight"), seed=seed)
                seed += 1
    print(f"Dummy dataset created at {OUT}")


if __name__ == "__main__":
    main()
