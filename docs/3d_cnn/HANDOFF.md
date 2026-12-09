# Team handoff

## Run the module

Use the isolated environment and train, resume and evaluation commands in [README.md](README.md). The real-data milestone starts once the team provides its authorized RWF-2000 copy. Record the validation manifest and compare it with the two-stream run before aggregating scores.

```python
from backend.r3d_inference import R3DPredictor

predictor = R3DPredictor("artifacts/r3d18/baseline/best.pt", device="auto")
predictions = predictor.predict(clips)
```

`clips` is a normalized `torch.float32` tensor shaped `(3, 16, 112, 112)` or `(B, 3, 16, 112, 112)`. Preprocess authorized offline video paths with `src.preprocess.read_video` and `src.preprocess.preprocess_clip` or load them through the shared RGB dataset. Each prediction contains `class_index`, `label`, `probability`, and a `probabilities` mapping. For evaluation use `predictor.probabilities(clips)`, which returns a `(B, 2)` CPU tensor in `NonFight, Fight` order. Check `predictor.device` for the resolved execution device.

## Compare with the two-stream run

Use `ground_truth`, `predicted_class`, and `prob_fight` from `predictions.csv` with the shared evaluator. `prob_nonfight` is also exported. Join per-clip predictions on `sample_id`, the first 24 hexadecimal characters of SHA-256 of the split-relative POSIX path such as `val/<class>/<filename>`. Generate IDs from the same manifest. They are pseudonymous join keys for an approved shared dataset. The filenames are omitted from the prediction export. Use `evaluation.json` to verify `source`, split digest, class mapping, configuration and `checkpoint_id` before combining runs.

## Share a trained checkpoint

Use a team-approved restricted storage location for `best.pt`, `last.pt` and `experiment.json`. Include the matching validation evidence, the `checkpoint_id` from `evaluation.json`, the Git commit hash, the data manifest digest and the environment versions. With `best.pt`, another teammate can run inference without downloading Kinetics weights. For resume, retain both checkpoint files in the same directory. Before sharing logs, review any local dataset paths recorded in configuration.

Checkpoints, videos, virtual environments, caches and credentials belong outside the contribution commits. The source tree uses `artifacts/r3d18/` for local generated outputs. Run commands and checklists are in [PROGRESS.md](PROGRESS.md).

## Push the branch and open a draft pull request

```bash
git status --short --branch
git push -u origin abhijith/3d-cnn
gh pr create --draft --base main --head abhijith/3d-cnn \
  --title "Add offline R3D-18 video classification" \
  --body "Adds R3D-18 training, checkpointing, evaluation, inference and benchmarking. CPU and MPS verification used generated inputs. RWF-2000 training is pending the team dataset."
```
