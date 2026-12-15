# R3D-18 and Two-Stream validation comparison

**Evaluation owner:** Akshay S A, Group 15, AJIET (VTU)  
**Date:** 15 December 2026

This comparison uses the shared 400-clip RWF-2000 validation partition, the `NonFight = 0` / `Fight = 1` label mapping, a threshold of `0.5` on `P(Fight)`, and the metric definitions in `src/evaluate.py`. The validation split was used for checkpoint and configuration selection, so these are validation results, not independent test scores.

## Results

| Model / configuration | Accuracy | Fight precision | Fight recall | Fight F1 | ROC AUC |
| --- | ---: | ---: | ---: | ---: | ---: |
| R3D-18, pretrained, epoch 4 of 4 | 83.75% | 87.29% | 79.00% | 82.94% | 0.9244 |
| Two-Stream, production 30:70 fusion | 79.50% | 77.31% | 83.50% | 80.29% | 0.8768 |
| Two-Stream, reference 50:50 fusion | 78.50% | 75.68% | 84.00% | 79.62% | 0.8626 |

## Prediction exports and checks

- Shared validation manifest: `results/val_manifest.csv`
- Reference 50:50 predictions: `results/twostream_preds.npy`, `results/twostream_preds.csv`
- Production 30:70 predictions: `results/twostream_preds_3070.npy`, `results/twostream_preds_3070.csv`
- Two-stream metrics table: `results/twostream_metrics_comparison.csv`
- Validation overlap mask: `results/val_overlap_mask.npy`

Both Two-Stream exports have shape `(2, 400)`, labels matching the validation manifest order, probabilities in `[0, 1]`, and no NaN values. The 50:50 export matched the 50-clip reference CSV at four decimals, and the 30:70 export matched the production columns of the 50-clip all-streams CSV at four decimals.

## Overlap sensitivity

Six validation clips have byte-identical training copies in the supplied dataset. Excluding those six clips (`val_overlap_mask.npy`), leaving 394 clips:

| Two-Stream configuration | Accuracy | Fight precision | Fight recall | Fight F1 | ROC AUC |
| --- | ---: | ---: | ---: | ---: | ---: |
| Reference 50:50 | 78.17% | 75.68% | 84.00% | 79.62% | 0.8585 |
| Production 30:70 | 79.19% | 77.31% | 83.50% | 80.29% | 0.8733 |

## Provenance and limitations

- R3D-18 was trained on the approved training view that excludes the six overlapping training copies; its measurements are recorded in [RWF2000_RESULTS.md](RWF2000_RESULTS.md).
- The Two-Stream checkpoints were supplied by Premswaroop; their training-split provenance is not recorded in this repository. This comparison is therefore validation-level, not yet leakage-controlled, until that training provenance is confirmed.
- The R3D-18 aggregate metrics are taken from the existing verification export. A paired per-clip comparison on the 394 non-overlap clips requires joining both models' prediction files on the shared validation manifest.
