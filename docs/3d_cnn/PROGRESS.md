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

- Work is on `abhijith/3d-cnn`. Implementation and tests are in local commit `671689a`. The [handoff](HANDOFF.md) gives the push and draft pull-request commands and checkpoint sharing process.
- Checked staged changes with `git diff --cached --check` and verified that artifacts and the virtual environment are ignored. Legacy and package-mode RGB imports worked. The existing ConvLSTM metadata still describes four classes. The original Finder metadata remains local.
- Resume the research milestone by setting `RWF_DATASET_DIR` to the authorized team dataset, then running `python -m backend.r3d_data --dataset-root "$RWF_DATASET_DIR"`. Follow with the pretrained baseline command from the README and retain its best and last checkpoints.
