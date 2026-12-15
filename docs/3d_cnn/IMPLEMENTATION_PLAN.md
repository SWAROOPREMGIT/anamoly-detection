# R3D-18 implementation plan

Abhijith · Group 15 · AJIET (VTU)

## Repository audit

- The checkout is on `abhijith/3d-cnn` at `3ef4460`, tracking `origin/abhijith/3d-cnn`. The starting worktree has two untracked Finder metadata files. The ConvLSTM, app, optical flow and `src_old` are outside the module's implementation scope.
- The active `src/dataset.py` returns `(RGB float32 tensor, Python integer label)`. Batching produces `(B, 3, 16, 112, 112)` and integer targets. `NonFight` is 0 and `Fight` is 1. The active loader accepts AVI and MP4. It augments training clips with a shared horizontal flip, crop and brightness adjustment, and applies deterministic preprocessing to validation clips.
- Active `src/preprocess.py` decodes RGB, samples 16 evenly spaced frames, resizes directly to 112 × 112, scales by 255 and applies the Kinetics-400 mean and standard deviation. Torchvision's weight transform uses those statistics with a 128 × 171 resize and 112 × 112 center crop. Keep the active geometry for the baseline and record it in every checkpoint. Any future resize or sampling comparison needs a separately versioned preprocessing contract agreed with the team.
- The root README describes the older pipeline. `src_old` has `config.py`, 128-square resizing plus cropping, the combined RGB/flow dataset, `preprocess_live`, and comparison helpers. Active `src` uses separate RGB and flow datasets and `evaluate(y_true, y_prob, name=..., out_dir=...)`. The R3D module can reuse the active RGB dataset and binary evaluator. A small import compatibility edit will expose the active dataset to `python -m backend...` while preserving the teammate's script entry points.
- The TensorFlow-oriented `backend/dataset_rwf2000.py` yields channel-last 64-square clips at `[0, 1]` and one-hot targets by default. The existing backend trainer can produce simulated metrics. The R3D trainer will use neither path for evidence.
- No official RWF-2000 train/validation tree was found in the checkout or nearby project and download locations searched. Repository samples and uploads are outside the benchmark. Use synthetic tensors and short generated test videos for local verification.

## Sequence

1. Pin an isolated Python 3.12 environment and verify device candidates on real R3D-18 operations. Keep optimizer and batch settings configurable.
2. Add the model factory, shared RGB contract and dataset checks. Keep normalization and training-only augmentation in the shared implementation.
3. Train with AdamW and cross-entropy, beginning with a head warm-up and then fine-tuning `layer4`. Checkpoint each completed epoch and select the best by validation F1 and then validation loss.
4. Add offline evaluation, anonymized prediction export, run comparison, and synchronized inference benchmarks. Keep synthetic provenance in every generated result.
5. Exercise the normal entry points with generated data and run the automated suite. Document the reproducible baseline and controlled follow-up experiments, then prepare the VTU section, presentation content and viva answers.
