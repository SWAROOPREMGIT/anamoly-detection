"""STEP 3: Explore the dataset. Run:  python src/explore_data.py"""
import cv2
import pandas as pd

from config import DATA_DIR, RESULTS_DIR, VIDEO_EXTS


def main():
    if not DATA_DIR.exists():
        raise SystemExit(f"Dataset folder not found: {DATA_DIR}\nPut RWF-2000 there (see README).")

    rows = []
    for split in ("train", "val"):
        for cls in ("Fight", "NonFight"):
            folder = DATA_DIR / split / cls
            if not folder.exists():
                print(f"[WARN] missing folder: {folder}")
                continue
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() not in VIDEO_EXTS:
                    continue
                cap = cv2.VideoCapture(str(p))
                rows.append({
                    "split": split, "class": cls, "file": p.name,
                    "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
                    "fps": round(cap.get(cv2.CAP_PROP_FPS), 2),
                    "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                    "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                })
                cap.release()

    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit("No videos found. Check the folder layout in the README.")

    RESULTS_DIR.mkdir(exist_ok=True)
    df.to_csv(RESULTS_DIR / "dataset_summary.csv", index=False)

    print("\nClips per split and class:")
    print(df.groupby(["split", "class"]).size().unstack(fill_value=0))
    print("\nResolution counts (top 5):")
    print(df.groupby(["width", "height"]).size().sort_values(ascending=False).head())
    print("\nFrames per clip / fps summary:")
    print(df[["frames", "fps"]].describe().round(1))
    bad = df[df["frames"] <= 0]
    print(f"\nUnreadable clips: {len(bad)}")
    print(f"\nSaved: {RESULTS_DIR / 'dataset_summary.csv'}")


if __name__ == "__main__":
    main()
