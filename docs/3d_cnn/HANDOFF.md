# Team handoff

## What to share

The four-epoch R3D-18 run on the authorized team benchmark is documented in [RWF2000_RESULTS.md](RWF2000_RESULTS.md). The [dataset audit](RWF2000_DATA_AUDIT.md) records the approved training view and split fingerprints.

Local outputs are under `artifacts/r3d18/rwf2000-2026-12-12/` in the original checkout.

| File | Use |
| --- | --- |
| `team-handoff/r3d18-aggregate-results.zip` | Start here for the report, evaluation JSON, full experiment configuration, training history, manifest digests, confusion matrix, ROC and training curves. |
| `team-handoff/r3d18-inference.pt` | Portable model weights for offline predictions. Share through team-approved restricted storage together with `team-handoff/CHECKPOINT_SHA256`. |
| `baseline/best.pt` and `baseline/last.pt` | Full checkpoints with optimizer and scheduler state. Keep both for checkpoint recovery or continuing the run. |
| `baseline/evaluation/predictions.csv` | Pseudonymous per-clip probabilities for restricted, paired validation checks. The aggregate bundle contains the approved summary. |
| `duplicate-details.private.json` | Exact overlap list for Akshay to verify and resolve in later dataset releases. Keep it with the dataset access group. |

The portable checkpoint carries the selected checkpoint ID, epoch, weights, and preprocessing metadata. It reproduces the full best checkpoint's probabilities and can run inference without the original Kinetics cache. The included `model-lab-evaluation.json` can be imported through the existing Model Laboratory to view the same validation metrics and plots.

## Offline inference

```python
import torch

from backend.r3d_inference import R3DPredictor
from src.preprocess import preprocess_clip, read_video

predictor = R3DPredictor("r3d18-inference.pt", device="auto")
clip = torch.from_numpy(preprocess_clip(read_video("/path/to/authorized-clip.avi")))
predictions = predictor.predict(clip)
```

The predictor also accepts a batch shaped `(B, 3, 16, 112, 112)`. `predictor.probabilities(clips)` returns `(B, 2)` in `NonFight, Fight` order. Check `predictor.device` for the actual execution device. Reproduction and resume commands are in [RWF2000_RESULTS.md](RWF2000_RESULTS.md) and [README.md](README.md).

## Compare with Premswaroop's Two-Stream model

1. Verify the same 400 validation videos and manifest SHA-256 `eac8f28def37d130724106a7711d619041ac69cdef4ecf6bde6c761be04aa317`. Use clip-level probabilities with one row per video. Keep each model's documented inference preprocessing.
2. Record each checkpoint's training data provenance. For a leakage-controlled comparison, both models need to exclude the six overlaps from training. The approved train digest is `095b5a91d6724fa10d57ef03ccecda2aebd0ae9a134733d38a881dc9247c6924`. Report any comparison from an unreconciled training split with that qualification.
3. Map `NonFight` to 0 and `Fight` to 1. Record the Two-Stream checkpoint and its RGB and flow fusion weights with the comparison. The weights were 0.50 and 0.50 at `f617620` and changed to 0.30 and 0.70 at `11f0d25`. The offline processor averages fused probabilities across three segments for each clip. Its model expects 10 channels per flow segment. The included `(2, 16, 112, 112)` cache uses a different format.
4. Score Fight at `P(Fight) >= 0.5`. Compute Fight precision, recall and F1 with zero-division set to zero. Compute ROC AUC from unthresholded Fight probabilities. Use `src.evaluate.evaluate(y_true, y_prob, threshold=0.5)` for the same definitions. The confusion matrix places actual labels on rows and predictions on columns.
5. For paired analysis on the approved corpus, generate IDs with `backend.r3d_data.sample_id`. It takes the first 24 hex characters of SHA-256 of the dataset-root-relative POSIX path including the split. Join locally on `sample_id`, then verify all 400 ground-truth labels agree. Use the same hardware, precision, batch size, warm-up, and timing scope for any latency comparison.

### Measured validation comparison

The completed comparison is recorded in [TWO_STREAM_COMPARISON.md](TWO_STREAM_COMPARISON.md). On the shared 400-clip validation manifest, Two-Stream production 30:70 reached 79.50% accuracy, 77.31% Fight precision, 83.50% Fight recall, 80.29% Fight F1 and 0.8768 ROC AUC; the preserved 50:50 reference reached 78.50%, 75.68%, 84.00%, 79.62% and 0.8626. R3D-18 reached 83.75%, 87.29%, 79.00%, 82.94% and 0.9244. Prediction exports and the combined metrics CSV are under `results/`. Because the Two-Stream checkpoints' training-split provenance is not recorded in this repository, the comparison remains validation-level until that provenance is confirmed.

The validation split was used to select the R3D-18 checkpoint. An unbiased assessment requires an independent test set with disjoint source footage.
