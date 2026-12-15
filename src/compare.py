from pathlib import Path
import numpy as np
import pandas as pd
from evaluate import evaluate

mask = np.load("results/val_overlap_mask.npy")
models = [m for m in ["3dcnn", "twostream"] if Path(f"results/{m}_preds.npy").exists()]
main_rows, clean_rows, thr_rows = [], [], []
for m in models:
    y_true, y_prob = np.load(f"results/{m}_preds.npy")
    y_true = y_true.astype(int)
    main_rows.append(evaluate(y_true, y_prob, name=m))
    keep = ~mask
    clean_rows.append(evaluate(y_true[keep], y_prob[keep], name=f"{m}_no_overlap"))
    for t in [0.3, 0.5, 0.7]:
        r = evaluate(y_true, y_prob, name=f"{m}_t{int(t * 100)}", threshold=t)
        thr_rows.append({"model": m, "threshold": t, "precision": r["precision"],
                         "recall": r["recall"], "f1": r["f1"]})
pd.DataFrame(main_rows).round(4).to_csv("results/comparison.csv", index=False)
pd.DataFrame(clean_rows).round(4).to_csv("results/comparison_no_overlap.csv", index=False)
pd.DataFrame(thr_rows).round(4).to_csv("results/threshold_analysis.csv", index=False)
print(pd.DataFrame(main_rows).round(4).to_string(index=False))
print(pd.DataFrame(clean_rows).round(4).to_string(index=False))
print(pd.DataFrame(thr_rows).round(4).to_string(index=False))