# R3D-18 progress

## Phase 0 · Repository audit · 9 December 2026

- Reviewed branch history, root README and requirements, the ConvLSTM model, its helpers and training scripts, and the active and archived data and evaluation code. Recorded the discovered contracts and README differences in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).
- Commands included `git status --short --branch`, `git log`, `git ls-files`, `diff -qr src_old src`, `rg --files`, source reads, and a filesystem search for RWF directories. No official local split was found. No model tests ran during the audit.
- The active loader and evaluator are the integration points. The existing application recordings and legacy simulated metrics are outside this contribution.

## Phase 1 · Environment and devices

- Added `requirements-r3d.txt` and ignored `/artifacts/r3d18/` in `.gitignore`. Created the isolated `venv/r3d18` with `python3.12 -m venv venv/r3d18` and installed the pinned dependencies with `python -m pip install -r requirements-r3d.txt`. The host's default Python was 3.14.6. The R3D environment uses 3.12.6, torch 2.9.1, torchvision 0.24.1 and OpenCV 4.12.0.
- `python -m pip check` passed. The default sandbox could not resolve PyPI or see the Metal device. The approved host process installed dependencies, downloaded the official weights into `artifacts/r3d18/torch`, and completed the MPS R3D-18 forward/backward probe. Auto picked CPU in the sandbox. CUDA was unavailable on this Apple Silicon Mac.

## Phase 2 · Model and input contract

- Added `backend/models/r3d_model.py`, `backend/r3d_runtime.py`, and `backend/r3d_data.py`. Updated `src/dataset.py` imports for both legacy script execution and `src.dataset` package imports.
- Initialized official `KINETICS400_V1` weights through the torchvision enum. The default binary head has 1,026 parameters, with 33,167,298 total. Verified channel order, validation dtype and geometry, and matching Kinetics-400 statistics. Direct shared resizing is versioned as `shared-rgb-v1`.

## Phase 3 · Training and checkpoints

- Added `backend/train_r3d.py`, `backend/r3d_checkpoint.py`, and `configs/r3d18.toml`. The trainer writes `best.pt`, `last.pt` and `experiment.json` at epoch boundaries. The configuration records which parameters update in each stage.
- Ran `python -m backend.train_r3d --synthetic --pretrained --epochs 1 --batch-size 1 --accumulate 2 --cpu-threads 2 --device cpu --run-dir artifacts/r3d18/pretrained-smoke`, then `python -m backend.train_r3d --resume artifacts/r3d18/pretrained-smoke/last.pt --epochs 2`. Both completed.
- A one-epoch pretrained MPS smoke run with `--warmup-epochs 0 --batch-size 1 --accumulate 2 --device mps` completed a `layer4` update and validation pass. Output is in `artifacts/r3d18/mps-pretrained-smoke/`.

## Phase 4 · Dataset integrity

- `python -m backend.r3d_data --dataset-root data/RWF-2000` stopped with a missing `train/NonFight` folder. The team dataset is the prerequisite for full training.
- Generated AVI tests verify both splits and class indices, the spawned worker path, normalization and validation determinism. The checks reject unreadable clips, wrong folder structure and byte-identical clips across splits. A validation file change invalidates the checkpoint's recorded fingerprint.

## Phase 5 · Experiments

- Added `backend/r3d_reports.py` and [EXPERIMENTS.md](EXPERIMENTS.md). Ran a two-epoch random-initialization CPU smoke with the same head-training settings as the pretrained CPU smoke.
- `python -m backend.r3d_reports --source synthetic_smoke --out artifacts/r3d18/smoke-comparison.csv` exported three runs. This CSV verifies tracking, configuration and checkpoint paths. RWF-2000 model comparisons await the benchmark dataset.

## Phase 6 · Evaluation and plots

- Added `backend/evaluate_r3d.py`. Ran `python -m backend.evaluate_r3d --checkpoint artifacts/r3d18/pretrained-smoke/best.pt --device cpu --batch-size 1 --cpu-threads 2`. Inspected the generated training curves, confusion matrix and ROC in `artifacts/r3d18/pretrained-smoke/evaluation/`. Prediction CSV and evaluation JSON were populated from the held-out generated tensors.
- The two-stream comparison needs matching validation predictions from the team. The export includes both class probabilities, pseudonymous IDs and a checkpoint identifier.

## Phase 7 · Inference and benchmarking

- Added `backend/r3d_inference.py` and `backend/benchmark_r3d.py`. Both CPU and MPS benchmark commands loaded the same MPS-trained synthetic `best.pt` with `--batch-size 1 --warmup 5 --iterations 25 --cpu-threads 2`. The MPS command also used `--reduced-precision`.
- Median FP32 forward times were 223.49 ms on CPU and 141.28 ms on MPS. MPS FP16 autocast measured 171.79 ms median and a maximum probability error of approximately `5.66 × 10^-5` relative to MPS FP32 on the measured clip. See the JSON results under `artifacts/r3d18/mps-pretrained-smoke/` and the full timing table in [EXPERIMENTS.md](EXPERIMENTS.md).
- Measurements use a generated clip. Real decoding time, throughput and predictive performance await authorized benchmark data. CUDA timing and CUDA AMP await an NVIDIA host.

## Phase 8 · Tests

- Added `tests/conftest.py`, `tests/test_r3d_data.py`, `tests/test_r3d_model.py`, `tests/test_r3d_training.py` and `tests/test_r3d_inference.py`.
- `python -m pytest -ra -q tests` with direct Metal access reported **23 passed, 1 skipped, 0 failed**. The CUDA case was skipped because the hardware was unavailable. The suite covers CPU updates, MPS execution, exact CPU resume equivalence, recovering an interrupted best checkpoint publication, split verification, generated video training, inference and export.

## Phases 9 and 10 · Organization and academic deliverables

- Used a dedicated TOML training config and isolated requirements. Generated artifacts stay in `artifacts/r3d18/` locally. The main entry points and reproducibility commands are in [README.md](README.md).
- Prepared [MODEL_CARD.md](MODEL_CARD.md), [HANDOFF.md](HANDOFF.md), the [VTU report section](VTU_REPORT_SECTION.md), [slide-ready PPT content](PPT_CONTENT.md) and [viva Q&A](VIVA.md). Verified the R3D research and RWF-2000 paper, the torchvision weights configuration and official PyTorch device, loss and AMP documentation.

## Phase 11 · Branch handoff

- Work is on `abhijith/3d-cnn`. Implementation and tests are in local commit `671689a`. The branch was later merged into main through PR #4.
- Checked staged changes with `git diff --cached --check` and verified that artifacts and the virtual environment are ignored. Legacy and package-mode RGB imports worked. The existing ConvLSTM metadata still describes four classes. The original Finder metadata remains local.
- Real-data training was pending the authorized team dataset at this stage.

## December 12 · RWF-2000 validation follow-up

- Fetched main through `f617620` and created `abhijith/r3d18-evaluation` in a separate worktree. Confirmed PRs #4 and #5 had merged. The frontend, shared R3D-18 implementation, and teammate modules were kept out of the evaluation diff.
- Found the team ZIP and extracted dataset in the original workspace. Inspected disk and archive metadata before using the existing extracted files. The volume reported 23–28 GiB free during preflight. `python -m backend.r3d_data --dataset-root "$RWF_DATASET_DIR"` found a cross-split duplicate. A full byte scan found six cross-split NonFight pairs, five additional same-class train copies and no label conflicts across exact matches. The user approved the local 1,594/400 symlink view. The [audit](RWF2000_DATA_AUDIT.md) documents the source and final fingerprints. The reproduction helper produced the identical manifests.
- The decoder accepted every original train and validation clip. The authorized view passed the trainer's full preflight. Checked RGB tensors and normalization, loaded the prior synthetic checkpoint, and ran `python -m pytest -ra -q -p no:cacheprovider tests/test_r3d_model.py tests/test_r3d_training.py tests/test_r3d_data.py tests/test_r3d_inference.py` with native Metal access. **23 passed, 1 CUDA skipped**. `python -m pip check` passed.
- Timed real clips before training on the 8 GiB Mac. Batch size 4 with one worker measured about 2.8 clips/s in head training, 3.0 in partial fine-tuning and 2.6 in validation in the short timing pilot. Used a four-epoch cap after that pilot. The trainer completed 4 epochs in 32.6 minutes of epoch time. The [results](RWF2000_RESULTS.md) list the exact configuration, reproduction commands and measured resource estimates.
- `backend.evaluate_r3d` scored all 400 validation clips on MPS. Recomputed metrics from the complete matching set of pseudonymous IDs and probabilities. Epoch 4 measured 83.75% accuracy, 87.29% Fight precision, 79.00% Fight recall, 82.94% Fight F1, and 0.9244 ROC AUC. Both full checkpoints reloaded. The portable checkpoint reproduced probabilities on one real validation clip per class on CPU.
- Ran the real-video benchmark and exported aggregate figures, normalized experiment metadata and model comparison inputs locally. The [handoff](HANDOFF.md) lists the prepared artifacts and the protocol for Premswaroop and Akshay.
- The training command completed in 38.0 minutes with 2.78 GiB peak process RSS. Observed epoch durations project to about 2.8 hours for the 20-epoch reference schedule without early stopping, before auditing and export.
- Inspected the three generated plots, checked the aggregate ZIP and its checksums, and verified that the existing Model Laboratory parser accepts the measured validation JSON. Prepared a shareable inference checkpoint separately from the full resume checkpoints.

## Final handoff verification

- Recomputed the five evaluation metrics and confusion matrix from all 400 predictions. The validation manifest and the documented timings match the recorded JSON. Reproduced the approved training and validation view in a fresh directory.
- The portable checkpoint SHA-256 matched, and every weight tensor and buffer matched `best.pt`. The ZIP passed its archive integrity check, and the 12 payload files matched its embedded SHA-256 manifest.
- Reran the four R3D test modules with native Metal access. **23 passed, 1 CUDA skipped, 0 failed** in 31.77 seconds. These tests use software fixtures. The real-data measurements come from the completed four-epoch baseline.

## December 15 - Two-Stream validation comparison

- Preserved the 50:50 reference predictions in `results/twostream_preds.npy` and `.csv`, generated the production 30:70 export in `results/twostream_preds_3070.npy` and `.csv`, and recorded both metric sets in `results/twostream_metrics_comparison.csv`.
- Both exports validated on the shared 400-clip manifest with shape `(2, 400)`, matching labels, probabilities in `[0, 1]` and no NaN. Both matched the corresponding columns of the 50-clip reference CSV.
- On 400 validation clips at threshold 0.5: 50:50 reference reached 78.50% accuracy, 75.68% Fight precision, 84.00% recall, 79.62% F1 and 0.8626 AUC; production 30:70 reached 79.50%, 77.31%, 83.50%, 80.29% and 0.8768. Excluding the six overlap-masked validation clips left the F1 scores unchanged and changed accuracy to 78.17% and 79.19%.
- Recorded the validation-level R3D-18 versus Two-Stream comparison in [TWO_STREAM_COMPARISON.md](TWO_STREAM_COMPARISON.md) and updated the report, slides and handoff summaries. Two-Stream training-split provenance still needs confirmation before claiming a leakage-controlled comparison.
