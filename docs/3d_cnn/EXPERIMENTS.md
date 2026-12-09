# R3D-18 experiments

## Controlled validation protocol

Use the team's supplied RWF-2000 train and validation partitions, the shared RGB preprocessing contract, seed 42, and the same device, worker count, batch size and accumulation for each comparison. Run the pretrained baseline first. Use the highest validation Fight F1 with validation loss as the tie-breaker. Preserve the epoch history and report both metrics for the selected checkpoint.

| Run | Main change from baseline | Validation accuracy, precision, recall, F1 and AUC |
| --- | --- | --- |
| Pretrained baseline | Kinetics-400 initialization, two-epoch head warm-up, then `layer4` fine-tuning | Pending authorized RWF-2000 training |
| Random initialization | Same training recipe with `--no-pretrained` | Pending baseline and dataset |
| Frozen backbone | Same pretrained initialization with `--finetune head` | Pending baseline and dataset |

The random-initialization comparison measures transfer learning under the fixed fine-tuning recipe. The frozen comparison measures the effect of allowing `layer4` to adapt. Keep a log of every run, including unfavorable outcomes. If time permits, repeat these configurations with additional fixed seeds and report run-to-run variation. The tuned split is used for validation. An independent test score would require a separate held-out dataset and a frozen configuration.

```bash
python -m backend.train_r3d --config configs/r3d18.toml \
  --dataset-root "$RWF_DATASET_DIR" --run-dir artifacts/r3d18/baseline
python -m backend.train_r3d --config configs/r3d18.toml \
  --dataset-root "$RWF_DATASET_DIR" --no-pretrained --run-dir artifacts/r3d18/random-init
python -m backend.train_r3d --config configs/r3d18.toml \
  --dataset-root "$RWF_DATASET_DIR" --finetune head --run-dir artifacts/r3d18/frozen-backbone
python -m backend.r3d_reports --out artifacts/r3d18/comparison.csv
```

Pass the same device and resource overrides to all three commands if you need them. The comparison CSV records all configurations, best-epoch validation metrics, seed, hardware, elapsed training and validation time, validation split SHA-256, and checkpoint path. Compare rows only when their validation fingerprints match. Use the evaluator for each `best.pt` to include AUC and per-clip predictions. Coordinate shared sample IDs, class order, split and scoring threshold before joining the two-stream results.

## Measured engineering checks

Local checks use generated tensors or generated fixture videos. The CPU runs verify official pretrained and random initialization, head training, checkpoint resume and export. The MPS run verifies partial fine-tuning with backward and AdamW on the Mac GPU. These runs use two synthetic training clips and two synthetic validation clips. `artifacts/r3d18/smoke-comparison.csv` records the three runs for implementation verification.

The timing runs used the same synthetic checkpoint and one generated clip per batch on an Apple M3. Each timing mode used five warm-ups and 25 synchronized passes.

| Mode | Mean ms | Median ms | P95 ms | Clips/s |
| --- | ---: | ---: | ---: | ---: |
| CPU float32, two threads | 227.54 | 223.49 | 244.97 | 4.39 |
| MPS float32 | 143.18 | 141.28 | 150.50 | 6.98 |
| MPS FP16 autocast | 172.15 | 171.79 | 181.72 | 5.81 |

MPS autocast changed the largest logit by `1.97 × 10^-4` and the largest probability by `5.66 × 10^-5` relative to MPS float32. The predicted class agreed on the measured clip. The checkpoint was 332,045,720 bytes and included training state. Peak process RSS was 992,280,576 bytes for the CPU run and 578,535,424 bytes for the MPS run. The MPS allocator snapshot after the forward pass was 135,121,664 bytes in both precision modes. These numbers cover the local synthetic execution only.

See [PROGRESS.md](PROGRESS.md) for executed commands, test status and local benchmark output. The RWF-2000 metrics, plots, trained checkpoint and real-video latency remain pending the team dataset.
