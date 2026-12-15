from pathlib import Path
import numpy as np
from dataset import VideoDataset

dup = {"aZxUVVqk_0.avi", "cw8fPfUL_0.avi", "E9SvEiNt_0.avi",
       "7emxm3za_0.avi", "ZCa5f4yq_0.avi", "xV69l7Vj_0.avi"}
d = VideoDataset(split="val")
mask = np.array([Path(p).name in dup for p, _ in d.samples])
np.save("results/val_overlap_mask.npy", mask)
print(len(mask), int(mask.sum()))