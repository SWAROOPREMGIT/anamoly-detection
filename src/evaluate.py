import json
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from sklearn.metrics import (accuracy_score, precision_score, recall_score, f1_score,
                             confusion_matrix, ConfusionMatrixDisplay, roc_curve, auc)

def evaluate(y_true, y_prob, name="model", threshold=0.5, out_dir="results"):
    y_true, y_prob = np.asarray(y_true), np.asarray(y_prob)
    y_pred = (y_prob >= threshold).astype(int)
    Path(out_dir).mkdir(exist_ok=True)
    fpr, tpr, _ = roc_curve(y_true, y_prob)
    metrics = {
        "model": name,
        "threshold": threshold,
        "accuracy": accuracy_score(y_true, y_pred),
        "precision": precision_score(y_true, y_pred, zero_division=0),
        "recall": recall_score(y_true, y_pred, zero_division=0),
        "f1": f1_score(y_true, y_pred, zero_division=0),
        "auc": auc(fpr, tpr),
    }
    json.dump(metrics, open(f"{out_dir}/{name}_metrics.json", "w"), indent=2)
    cm = confusion_matrix(y_true, y_pred)
    ConfusionMatrixDisplay(cm, display_labels=["NonFight", "Fight"]).plot(cmap="Blues")
    plt.title(f"Confusion matrix: {name}")
    plt.savefig(f"{out_dir}/{name}_confusion.png", dpi=200, bbox_inches="tight")
    plt.close()
    plt.plot(fpr, tpr, label=f"AUC = {metrics['auc']:.3f}")
    plt.plot([0, 1], [0, 1], "--", color="gray")
    plt.xlabel("False positive rate")
    plt.ylabel("True positive rate")
    plt.title(f"ROC curve: {name}")
    plt.legend()
    plt.savefig(f"{out_dir}/{name}_roc.png", dpi=200, bbox_inches="tight")
    plt.close()
    return metrics

if __name__ == "__main__":
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 400)
    p = np.clip(y * 0.6 + rng.normal(0.2, 0.25, 400), 0, 1)
    print(evaluate(y, p, name="dummy"))