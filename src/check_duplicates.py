import hashlib
from pathlib import Path
from collections import defaultdict

root = Path(r"C:\datasets\RWF-2000")

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

index = defaultdict(list)
for split in ["train", "val"]:
    for cls in ["Fight", "NonFight"]:
        for p in sorted((root / split / cls).glob("*")):
            if p.suffix.lower() in {".avi", ".mp4"}:
                index[sha(p)].append((split, cls, p.name))

cross = [v for v in index.values() if {s for s, _, _ in v} == {"train", "val"}]
within = [v for v in index.values() if len(v) > 1 and len({s for s, _, _ in v}) == 1]
conflict = [v for v in index.values() if len({c for _, c, _ in v}) > 1]
print("groups with train and val copies:", len(cross))
for g in cross:
    print(g)
print("groups with duplicates inside one split:", len(within))
print("groups with contradicting labels:", len(conflict))