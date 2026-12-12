from pathlib import Path
from preprocess import read_video
from flow_stack import compute_flow_stack

p = next(Path(r"C:\datasets\RWF-2000\train\Fight").glob("*"))
print(compute_flow_stack(read_video(str(p))).shape)