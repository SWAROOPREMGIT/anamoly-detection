# R3D-18 validation on RWF-2000

**83.75% accuracy, 82.94% Fight F1 and 0.9244 ROC AUC** on the supplied 400-clip validation partition. The selected checkpoint is epoch 4 of 4 in the Apple M3 run.

| Accuracy | Fight precision | Fight recall | Fight F1 | ROC AUC |
| ---: | ---: | ---: | ---: | ---: |
| 83.75% | 87.29% | 79.00% | 82.94% | 0.9244 |

| Actual / predicted | NonFight | Fight |
| --- | ---: | ---: |
| NonFight | 177 | 23 |
| Fight | 42 | 158 |

Accuracy was based on 335 correct clip predictions. Fight is class 1 and is predicted at `P(Fight) >= 0.5`. F1 is binary and AUC uses the unthresholded class probability. The split was used for selection and these are validation results.

## Experiment

- Used 1,594 train clips and 400 validation clips. The authorized training view removed six exact overlaps from train while retaining the validation partition. See [RWF2000_DATA_AUDIT.md](RWF2000_DATA_AUDIT.md) for all fingerprints and excluded-count details.
- Training code was main commit `f617620`. The checkpoint ID is `869af36c373b4822b31f66a860b56325`. The best checkpoint is chosen by validation Fight F1, then validation loss.
- Apple M3 with 8 GiB unified memory, Python 3.12.6, PyTorch 2.9.1, torchvision 0.24.1, OpenCV 4.12.0. Training and validation used MPS and float32.
- Kinetics-400 initialization, AdamW, learning rate and weight decay `1e-4`, dropout 0.3, gradient norm cap 1.0 and seed 42. Batch size 4, accumulation 1, one data worker and two CPU threads. Train the head for two epochs, then fine-tune `layer4` for two. The run's four-epoch cap was chosen from a timing pilot.
- Total epoch time was 32.6 minutes including validation. The training command took 38.0 minutes including preflight and checkpoint I/O. Peak process RSS was 2.78 GiB. A 20-epoch reference run without early stopping projects to approximately 2.8 hours from the observed head and fine-tuning epochs on this Mac. This projection excludes auditing and export. To allocate lab compute, start with a CUDA workstation or approved cluster with a 12 GiB-class GPU, 16 GiB host RAM and a local SSD. Treat this as a planning allocation and verify memory and throughput on the first batches. The data payload is about 13.3 GiB unpacked. Budget additional space for the environment, checkpoints, and the archive if retained.

| Epoch | Stage | Train loss | Train accuracy | Val loss | Val accuracy | Fight F1 | Minutes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | head | 0.7061 | 55.83% | 0.6108 | 68.25% | 62.97% | 7.94 |
| 2 | head | 0.6099 | 67.63% | 0.5366 | 75.50% | 73.66% | 8.02 |
| 3 | layer4 | 0.6079 | 77.54% | 0.3943 | 83.75% | 81.79% | 8.25 |
| 4 | layer4 | 0.4669 | 84.57% | 0.4338 | 83.75% | 82.94% | 8.38 |

The selected checkpoint's MPS float32 benchmark used one real validation clip per forward batch, five warm-ups, and 25 synchronized repetitions. It measured 152.50 ms median forward, 157.80 ms P95 forward, and 80.09 ms median decode and preprocessing. Decode and preprocessing were timed separately on 20 validation clips, and the forward times exclude upload and device transfer.

## Reproduce or continue

Start from the evaluation branch with the [R3D-18 environment](README.md#environment) installed and the team dataset available. Use the [dataset audit instructions](RWF2000_DATA_AUDIT.md#reproduce-the-approved-view) to create and set `RWF_VIEW`. Set `R3D_RUN` to a fresh ignored output directory for a reproducible run.

```bash
export TORCH_HOME="$PWD/artifacts/r3d18/torch"
export R3D_RUN="$PWD/artifacts/r3d18/mps-validation"
python -m backend.train_r3d --config configs/r3d18.toml \
  --dataset-root "$RWF_VIEW" --run-dir "$R3D_RUN" --epochs 4 \
  --device mps --workers 1 --cpu-threads 2 --amp off
python -m backend.evaluate_r3d --checkpoint "$R3D_RUN/best.pt" \
  --dataset-root "$RWF_VIEW" --out-dir "$R3D_RUN/evaluation" \
  --device mps --batch-size 4 --workers 1 --cpu-threads 2
python -m backend.benchmark_r3d --checkpoint "$R3D_RUN/best.pt" \
  --dataset-root "$RWF_VIEW" --device mps --batch-size 1 --warmup 5 \
  --iterations 25 --preprocessing-samples 20 --cpu-threads 2 \
  --output "$R3D_RUN/benchmark-mps.json"
```

To continue the reference schedule on an authorized NVIDIA lab system, copy full `best.pt` and `last.pt` into the same run directory. Recreate the approved data view from the same source bytes, activate the CUDA environment, and resume from the absolute run directory.

```bash
python -m backend.train_r3d --resume "$R3D_RUN/last.pt" --epochs 20 \
  --dataset-root "$RWF_VIEW" --device cuda --amp on --workers 2
```

The resume command verifies both saved fingerprints. Device and precision changes can affect numeric reproducibility. The 400-clip validation digest is `eac8f28def37d130724106a7711d619041ac69cdef4ecf6bde6c761be04aa317`. See [HANDOFF.md](HANDOFF.md) for the portable weights, local figures, and the protocol used for the completed [Two-Stream comparison](TWO_STREAM_COMPARISON.md). Independent testing and the 20-epoch reference run remain pending.
