"""Build the approved RWF-2000 evaluation symlink view for the audited team copy."""

import argparse
import hashlib
import json
from pathlib import Path

from backend.r3d_data import audit_rwf, rwf_dataset


EXPECTED_SPLITS = {
    "train": "bc46a4f836bf49c7d28068b3b4a607f676ebca9425640763d8013dd3729d960e",
    "val": "eac8f28def37d130724106a7711d619041ac69cdef4ecf6bde6c761be04aa317",
}
EXPECTED_TRAIN_VIEW = "095b5a91d6724fa10d57ef03ccecda2aebd0ae9a134733d38a881dc9247c6924"


def scan_split(root: Path, split: str) -> list[tuple[Path, int, str]]:
    manifest = hashlib.sha256()
    clips = []
    for filename, label in rwf_dataset(root, split).samples:
        path = Path(filename)
        relative = path.relative_to(root)
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        line = json.dumps([relative.as_posix(), label, digest], ensure_ascii=True)
        manifest.update(line.encode("ascii") + b"\n")
        clips.append((relative, label, digest))
    if manifest.hexdigest() != EXPECTED_SPLITS[split]:
        raise ValueError(f"The supplied {split} manifest differs from the team's audited release.")
    return clips


def create_view(root: Path, view: Path) -> dict:
    root = root.resolve(strict=True)
    view = view.resolve()
    if view.is_relative_to(root) or root.is_relative_to(view):
        raise ValueError("Place the view outside the original dataset directory.")
    if view.exists():
        raise FileExistsError(f"Choose a new view directory. {view} already exists.")

    train = scan_split(root, "train")
    validation = scan_split(root, "val")
    validation_hashes = {digest for _, _, digest in validation}
    excluded = [(path, label) for path, label, digest in train if digest in validation_hashes]
    if len(excluded) != 6 or any(label != 0 for _, label in excluded):
        raise ValueError("The scan did not reproduce the six approved NonFight exclusions.")
    retained = [path for path, _, digest in train if digest not in validation_hashes]

    view.mkdir(parents=True, exist_ok=False)
    for relative in retained + [path for path, _, _ in validation]:
        link = view / relative
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(root / relative)

    _, audit = audit_rwf(view, decode=False)
    if audit["train"]["sha256"] != EXPECTED_TRAIN_VIEW or audit["val"]["sha256"] != EXPECTED_SPLITS["val"]:
        raise ValueError("The generated view differs from the approved train or validation manifest.")
    return {"view": audit, "excluded_train": len(excluded)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True, help="New local directory for links")
    args = parser.parse_args()
    try:
        audit = create_view(args.dataset_root, args.out_dir)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Cannot prepare the approved view: {exc}\n")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
