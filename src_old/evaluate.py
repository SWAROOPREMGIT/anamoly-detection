"""STEP 8: Evaluation. Teammates call evaluate() with their model's predictions.

    from evaluate import evaluate
    evaluate("3D CNN", y_true, y_prob)          # y_prob = probability of class 'Fight'

Saves per model:  results/<name>_confusion.png, results/<name>_roc.png
Appends a row to: results/metrics.csv   (used to compare models side by side)
Run  python src/evaluate.py  for a demo with random dummy predictions.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, precision_score, recall_score, f1_score,
                             confusion_matrix, roc_curve, roc_auc_score)

from config import RESULTS_DIR


def _safe_name(name):
    return "".join(c if c.isalnum() else "_" for c in name).strip("_")


def evaluate(name, y_true, y_prob, threshold=0.5, latency_ms=None, out_dir=RESULTS_DIR):
    """y_true: 0/1 labels. y_prob: predicted probability of Fight (0..1)."""
    out_dir.mkdir(exist_ok=True)
    y_true = np.asarray(y_true).astype(int)
    y_prob = np.asarray(y_prob).astype(float)
    y_pred = (y_prob >= threshold).astype(int)
    tag = _safe_name(name)

    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = cm.ravel()
    metrics = {
        "model": name,
        "threshold": threshold,
        "accuracy": accuracy_score(y_true, y_pred),
        "precision": precision_score(y_true, y_pred, zero_division=0),
        "recall": recall_score(y_true, y_pred, zero_division=0),
        "f1": f1_score(y_true, y_pred, zero_division=0),
        "auc": roc_auc_score(y_true, y_prob) if len(set(y_true)) > 1 else float("nan"),
        "TP": int(tp), "FP": int(fp), "FN": int(fn), "TN": int(tn),
        "latency_ms": latency_ms,
    }

    # Confusion matrix plot
    fig, ax = plt.subplots(figsize=(4, 4))
    ax.imshow(cm, cmap="Blues")
    ax.set_xticks([0, 1]); ax.set_xticklabels(["NonFight", "Fight"])
    ax.set_yticks([0, 1]); ax.set_yticklabels(["NonFight", "Fight"])
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual"); ax.set_title(f"{name}: confusion matrix")
    for (i, j), v in np.ndenumerate(cm):
        ax.text(j, i, str(v), ha="center", va="center",
                color="white" if v > cm.max() / 2 else "black")
    fig.tight_layout(); fig.savefig(out_dir / f"{tag}_confusion.png", dpi=150); plt.close(fig)

    # ROC curve plot
    if len(set(y_true)) > 1:
        fpr, tpr, _ = roc_curve(y_true, y_prob)
        fig, ax = plt.subplots(figsize=(4.5, 4))
        ax.plot(fpr, tpr, label=f"AUC = {metrics['auc']:.3f}")
        ax.plot([0, 1], [0, 1], "--", color="gray")
        ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate")
        ax.set_title(f"{name}: ROC"); ax.legend()
        fig.tight_layout(); fig.savefig(out_dir / f"{tag}_roc.png", dpi=150); plt.close(fig)

    # Append / replace row in metrics.csv
    csv = out_dir / "metrics.csv"
    row = pd.DataFrame([metrics])
    if csv.exists():
        old = pd.read_csv(csv)
        old = old[old["model"] != name]
        row = pd.concat([old, row], ignore_index=True)
    row.to_csv(csv, index=False)

    print(f"\n[{name}] acc={metrics['accuracy']:.3f}  precision={metrics['precision']:.3f}  "
          f"recall={metrics['recall']:.3f}  f1={metrics['f1']:.3f}  auc={metrics['auc']:.3f}")
    return metrics


def compare_models(out_dir=RESULTS_DIR):
    """Bar chart comparing every model in metrics.csv (3D CNN vs two-stream, etc.)."""
    df = pd.read_csv(out_dir / "metrics.csv")
    cols = ["accuracy", "precision", "recall", "f1"]
    ax = df.set_index("model")[cols].plot(kind="bar", figsize=(7, 4), ylim=(0, 1), rot=0)
    ax.set_title("Model comparison"); ax.set_ylabel("score")
    plt.tight_layout(); plt.savefig(out_dir / "model_comparison.png", dpi=150); plt.close()


def predict_dataset(model, loader, device="cpu", flow=False):
    """Run a trained PyTorch model over a loader -> (y_true, y_prob_of_fight).
    The model must output 2 logits (NonFight, Fight)."""
    import torch
    model.eval().to(device)
    ys, ps = [], []
    with torch.no_grad():
        for batch in loader:
            if flow:
                rgb, fl, y = batch
                out = model(rgb.to(device), fl.to(device))
            else:
                rgb, y = batch
                out = model(rgb.to(device))
            ps.extend(torch.softmax(out, dim=1)[:, 1].cpu().numpy().tolist())
            ys.extend(y.numpy().tolist())
    return np.array(ys), np.array(ps)


if __name__ == "__main__":
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 400)
    good = np.clip(y * 0.6 + rng.normal(0.2, 0.2, 400), 0, 1)     # fake "good" model
    meh = np.clip(y * 0.3 + rng.normal(0.35, 0.25, 400), 0, 1)    # fake "weaker" model
    evaluate("Dummy 3D CNN", y, good, latency_ms=25)
    evaluate("Dummy Two-Stream", y, meh, latency_ms=60)
    compare_models()
    print("Check the results/ folder for the PNGs and metrics.csv")
