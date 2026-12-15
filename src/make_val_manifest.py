import csv
import hashlib
from pathlib import Path
from dataset import VideoDataset, ROOT

d = VideoDataset(split="val")
rows = []
for i, (p, label) in enumerate(d.samples):
    rel = Path(p).relative_to(ROOT).as_posix()
    sid = hashlib.sha256(rel.encode()).hexdigest()[:24]
    rows.append((i, rel, label, sid))
with open("results/val_manifest.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["index", "path", "label", "sample_id"])
    w.writerows(rows)
print(len(rows), sum(r[2] for r in rows))
