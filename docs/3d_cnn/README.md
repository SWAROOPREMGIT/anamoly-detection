# Offline RGB classification with R3D-18

Abhijith · Group 15 · AJ Institute of Engineering and Technology (VTU)

A 2D convolution looks for patterns across the height and width of one image. A 3D convolution spans height, width, and several frames. It can learn both what an object looks like and how the scene changes over time. This module assigns one of two benchmark labels to each short RGB clip.

## Measured benchmark

The [RWF-2000 results](RWF2000_RESULTS.md) document the completed four-epoch MPS run and its selected checkpoint. See the [dataset audit](RWF2000_DATA_AUDIT.md) for the approved training view. It excludes six overlapping training copies and retains the full 400-clip validation partition. Use the report's commands to reproduce this run.

## Architecture and inputs

```mermaid
flowchart LR
    A[16 sampled RGB frames] --> B[Resize and normalize]
    B --> C[3D stem and four residual stages]
    C --> D[Global average pooling]
    D --> E[Dropout and binary linear head]
    E --> F[Two logits per clip]
```

The torchvision R3D-18 backbone uses a 3D convolutional stem and four residual stages with two blocks each. The residual connections give gradients shorter paths through the network. Global average pooling reduces the final spatial and temporal feature maps to 512 features per clip. Transfer learning initializes the backbone with `R3D_18_Weights.KINETICS400_V1`. The default classifier is dropout followed by a linear layer with two outputs. `--hidden-features` optionally inserts a hidden projection and ReLU. The default binary model has 33,167,298 parameters, including 1,026 in its classifier. [Tran et al., CVPR 2018](https://openaccess.thecvf.com/content_cvpr_2018/html/Tran_A_Closer_Look_CVPR_2018_paper.html) · [Torchvision R3D-18](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.video.r3d_18.html)

| Item | Contract |
| --- | --- |
| Class order | `0 = NonFight`, `1 = Fight` |
| Clip | Dense `float32` RGB, `(3, 16, 112, 112)` in `C, T, H, W` order |
| Batch | `(B, 3, 16, 112, 112)` and `torch.long` target indices shaped `(B,)` |
| Model output | Two raw logits per clip |
| Reported prediction | Softmax probabilities in class order. The shared evaluator uses `P(Fight) >= 0.5`, including exact ties. |

The shared loader uniformly samples 16 positions over decoded frames. Very short clips repeat frames. It resizes each selected RGB frame directly to 112 × 112, divides pixel values by 255 and normalizes with mean `(0.43216, 0.394666, 0.37645)` and standard deviation `(0.22803, 0.22145, 0.216989)`. These are the Kinetics-400 weight statistics. The torchvision reference instead resizes to 128 × 171 and center-crops to 112 × 112. Keep `shared-rgb-v1` in training and inference for this baseline. A coordinated spatial or temporal sampling change needs a new preprocessing version and its own experiment. The CLI fixes frame count and uses uniform whole-clip sampling, so a constant frame-stride option does not apply. [Torchvision weight transforms](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.video.r3d_18.html)

## Environment

Run commands from the repository root. Python 3.12.6, PyTorch 2.9.1 and torchvision 0.24.1 were verified on Apple Silicon. This virtual environment uses a separate requirements file for the R3D module.

### macOS Apple Silicon

```bash
python3.12 -m venv venv/r3d18
source venv/r3d18/bin/activate
python -m pip install -r requirements-r3d.txt
python -m pip check
export TORCH_HOME="$PWD/artifacts/r3d18/torch"
```

The first pretrained run needs access to torchvision's official weight file or a copy in the Torch cache. Once cached, training can initialize offline. Inference reconstructs the model from the fine-tuned checkpoint and works without the original Kinetics file.

### NVIDIA Linux

Use a host with a driver compatible with the chosen CUDA wheel. The commands below select the official CUDA 12.8 build. Use the corresponding wheel index from the PyTorch install table if your host requires another supported variant. [PyTorch wheel matrix](https://pytorch.org/get-started/previous-versions/#v291)

```bash
nvidia-smi
python3.12 -m venv venv/r3d18-cuda
source venv/r3d18-cuda/bin/activate
python -m pip install torch==2.9.1 torchvision==0.24.1 \
  --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements-r3d.txt
python -m pip check
export TORCH_HOME="$PWD/artifacts/r3d18/torch"
python -c 'import torch; print(torch.__version__, torch.version.cuda); assert torch.cuda.is_available()'
```

`--device auto` tries CUDA, then MPS, then CPU. It runs the model at its actual input shape and checks backward on the intended trainable stages before using an accelerator for training. An explicit accelerator request reports any failure with the PyTorch reason. The local desktop sandbox hid Metal. The same Python environment passed the forward, backward and optimizer checks from a process with direct host access. Use `--device cpu` on environments without Metal access. Leave `PYTORCH_ENABLE_MPS_FALLBACK` unset for native MPS verification. Training uses CUDA AMP by default when available and float32 on CPU and MPS. Validation uses float32. [PyTorch MPS backend](https://docs.pytorch.org/docs/2.9/notes/mps.html) · [PyTorch AMP examples](https://docs.pytorch.org/docs/2.9/notes/amp_examples.html)

## Dataset audit and training

Set `RWF_DATASET_DIR` to an authorized audited copy with `train/{NonFight,Fight}` and `val/{NonFight,Fight}`. For the December 2026 team release, use the [approved local view](RWF2000_DATA_AUDIT.md) as the dataset root. These are the two supplied partitions. The shared loader accepts `.avi` and `.mp4`. The paper describes an 80/20 split of 2,000 clips. This project uses the supplied `val` folder for checkpoint selection and reports its scores as validation results. [Cheng et al., RWF-2000 data collection](https://arxiv.org/html/1911.05913v3#S3.SS1)

```bash
export RWF_DATASET_DIR="/absolute/path/to/team/RWF-2000"
python -m backend.r3d_data --dataset-root "$RWF_DATASET_DIR"
python -m backend.train_r3d --config configs/r3d18.toml \
  --dataset-root "$RWF_DATASET_DIR" --run-dir artifacts/r3d18/baseline
```

On the configured NVIDIA host, add `--device cuda --amp on --workers 2`. On a memory-constrained Mac, try `--device mps --batch-size 1 --accumulate 4`. This keeps roughly four clips per optimizer update. Batch normalization still sees the smaller batch. Use the same batch and accumulation settings across experiments you intend to compare.

The preflight reads the folder labels, records class counts and checks decoding, tensor shape, finite values and valid normalized pixel ranges. It hashes file bytes to catch exact train/validation duplicates and contradictory directory labels for exact copies. It fingerprints each split for resuming and evaluation. Compare counts and source provenance with the team. Re-encoded copies, overlapping source clips and incorrect human annotations require source-level review.

Cross-entropy takes raw logits and penalizes a low probability on the correct class. Backpropagation computes its gradients. AdamW uses them to update the trainable weights and applies decoupled weight decay. The baseline trains the head for two epochs, then unfreezes `layer4`. Earlier batch-normalization layers hold their running statistics. Dropout, weight decay, shared training-only augmentation and early stopping help control overfitting. `ReduceLROnPlateau` halves the learning rate after validation loss stalls. Gradient accumulation averages over actual clips, including a partial final update. The default gradient norm cap of 1.0 limits unusually large updates during fine-tuning. [PyTorch cross-entropy](https://docs.pytorch.org/docs/2.9/generated/torch.nn.CrossEntropyLoss.html)

`best.pt` selects the highest Fight F1, then the lowest validation loss, keeping the earlier epoch if both are equal. `last.pt` records every completed epoch and includes optimizer, scheduler and AMP scaler state. Early stopping uses the same ordering, with patience counted after the fine-tuning transition for multi-stage runs. `experiment.json` records the seed, configuration, execution device, epoch times and measured metrics.

```bash
python -m backend.train_r3d --resume artifacts/r3d18/baseline/last.pt --epochs 25
```

`--epochs` is the total target. Resume reuses the saved configuration and checks both dataset fingerprints. Keep `best.pt` beside `last.pt` to preserve the earlier best epoch. Ctrl-C leaves the previous completed epoch available. If a stop occurs during the first epoch, start the run again. For a completed early stop, `--patience` can extend the wait. The baseline reseeds each epoch and its loader. Expect possible numerical changes across devices, worker counts and software versions.

## Offline evaluation and benchmarking

```bash
python -m backend.evaluate_r3d --checkpoint artifacts/r3d18/baseline/best.pt \
  --dataset-root "$RWF_DATASET_DIR" --out-dir artifacts/r3d18/baseline/evaluation
python -m backend.benchmark_r3d --checkpoint artifacts/r3d18/baseline/best.pt \
  --dataset-root "$RWF_DATASET_DIR" --batch-size 1 --warmup 5 --iterations 25 \
  --output artifacts/r3d18/baseline/benchmark.json
python -m backend.r3d_reports --out artifacts/r3d18/comparison.csv
```

Evaluation reuses the active shared scorer. `predictions.csv` contains both class probabilities, class indices, labels, hashed sample IDs and a checkpoint ID. `evaluation.json` preserves the preprocessing contract and split fingerprint. The plots cover train and validation loss, train and validation accuracy, validation F1, learning rate, the confusion matrix and the ROC curve.

| Metric | Meaning |
| --- | --- |
| Loss | Mean cross-entropy per clip. It captures the probability given to the correct class. |
| Accuracy | Correct predictions divided by all clips. |
| Fight precision | True Fight predictions divided by all clips predicted Fight. |
| Fight recall | True Fight predictions divided by all Fight clips. |
| Fight F1 | Harmonic mean of Fight precision and recall. |
| Confusion matrix | Counts by true class on rows and predicted class on columns. |
| ROC and AUC | ROC plots the Fight true-positive rate against the false-positive rate across thresholds. AUC summarizes how well the scores rank the two classes. |

The benchmark warms up the model and synchronizes accelerator work before recording each elapsed time. It reports mean, median and P95 batch latency, clips per second, parameter count, checkpoint bytes and process peak RSS where the platform exposes it. CUDA reports peak allocated GPU bytes. MPS reports an allocation snapshot after the forward pass. With real clips, decoding and preprocessing are timed per clip outside the forward timer. Host-to-device transfers and probability formatting are outside that timer. `--reduced-precision` measures conditional MPS or CUDA FP16 autocast on the same batch and reports logit error, probability error and label agreement with float32. The timer describes offline forward execution for the chosen device and batch size. [PyTorch 2.9.1 autocast implementation](https://github.com/pytorch/pytorch/blob/v2.9.1/torch/amp/autocast_mode.py)

## Generated-input verification

```bash
python -m pytest -ra -q tests/test_r3d_*.py
python -m backend.train_r3d --synthetic --no-pretrained --device cpu \
  --epochs 1 --batch-size 1 --accumulate 2 --run-dir artifacts/r3d18/smoke
python -m backend.evaluate_r3d --checkpoint artifacts/r3d18/smoke/best.pt --device cpu
python -m backend.benchmark_r3d --checkpoint artifacts/r3d18/smoke/best.pt --device cpu
python -m backend.r3d_reports --source synthetic_smoke --out artifacts/r3d18/smoke-comparison.csv
```

`synthetic_smoke` exercises the code with generated colored noise. Its classification scores measure fixture behavior only. The tests also generate short videos to verify shared decoding, augmentation, class mapping and split checks. Use `python -m pytest -ra -q tests/test_r3d_*.py` for the R3D suite. The existing `src/test_*.py` files are standalone, dataset-dependent scripts.

[Experiments](EXPERIMENTS.md) · [Model card](MODEL_CARD.md) · [Handoff](HANDOFF.md) · [Progress](PROGRESS.md)
