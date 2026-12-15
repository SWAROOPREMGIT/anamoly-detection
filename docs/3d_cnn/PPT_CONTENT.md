# Slide-ready content for the final PPT

Abhijith · AJIET · VTU · Group 15

## 1. Problem and contribution

- Classify a short offline RGB clip as `NonFight` or `Fight`.
- Use motion across frames alongside scene appearance.
- Individual contribution covers R3D-18, training, checkpoint recovery, and inference benchmarking.

Speaker note. Explain that each clip has one dataset label. Short and ambiguous clips can be hard to classify reliably.

## 2. Data and methodology

- RWF-2000 uses 1,600 training and 400 held-out clips in its published 80/20 partition.
- The team uses all 400 held-out clips for validation and checkpoint selection. The approved train view contains 1,594 clips after excluding six exact overlaps.
- Sample 16 RGB frames and resize to 112 × 112. Apply Kinetics-400 channel statistics.
- Use the shared augmentation on the training split. Check decoding and exact duplicate files.

Graphic. Show `Authorized clip → RGB → 16 frames → normalized tensor` using boxes and arrows. [RWF-2000 paper](https://arxiv.org/abs/1911.05913)

## 3. R3D-18 architecture

- Input `(B, 3, 16, 112, 112)` in batch, channel, time, height and width order.
- 3D convolution learns spatial and temporal features together.
- Kinetics-400 backbone → four residual stages → pooled 512 features → dropout → two logits.
- `0 = NonFight`, `1 = Fight`.

Graphic. Use the architecture diagram in [README.md](README.md). [R3D research](https://openaccess.thecvf.com/content_cvpr_2018/html/Tran_A_Closer_Look_CVPR_2018_paper.html) · [Torchvision weights](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.video.r3d_18.html)

## 4. Training and checkpoint selection

- Train the head for two epochs, then fine-tune `layer4` for two epochs on Apple M3 MPS.
- Use raw logits with cross-entropy, AdamW and learning rate `10^-4`.
- Control overfitting with dropout `0.3`, weight decay, training augmentation, and early stopping.
- Select `best.pt` by validation Fight F1 and loss. Resume from `last.pt`.

Speaker note. Explain that a full model checkpoint includes the optimizer and learning-rate scheduler state and that a resume starts at the next completed epoch.

## 5. Controlled validation comparison

| Configuration | Accuracy | Fight precision | Fight recall | Fight F1 | AUC |
| --- | --- | --- | --- | --- | --- |
| Pretrained R3D-18, epoch 4 of 4 | 83.75% | 87.29% | 79.00% | 82.94% | 0.9244 |
| Random initialization | Pending | Pending | Pending | Pending | Pending |
| Pretrained frozen backbone | Pending | Pending | Pending | Pending | Pending |
| Two-stream team model, production 30:70 | 79.50% | 77.31% | 83.50% | 80.29% | 0.8768 |
| Two-stream team model, reference 50:50 | 78.50% | 75.68% | 84.00% | 79.62% | 0.8626 |

Speaker note. Fight is the positive class, with threshold 0.5. On 400 validation clips the confusion matrix was TN 177, FP 23, FN 42, TP 158. Use the confusion matrix, ROC and learning curves from the aggregate bundle. Two-Stream used the same 400-clip validation manifest; 30:70 is the production configuration and 50:50 the preserved reference. The Two-Stream training-split provenance is not recorded here, so the comparison is validation-level.

## 6. Engineering verification and latency

- CPU smoke test verified pretrained initialization, training, resume and export.
- Apple M3 GPU smoke test verified a `layer4` update with AdamW.
- Synthetic FP32 forward median, batch 1, was **223.49 ms CPU** and **141.28 ms MPS** on this machine.
- Trained R3D-18 on real validation inputs measured 152.50 ms median forward, 157.80 ms P95 forward, and 80.09 ms median decode and preprocessing on MPS.

Speaker note. Both forward benchmarks used five warm-ups and 25 measured passes. The trained-model run repeated one authorized input. The separate decode benchmark used 20 authorized validation clips.

## 7. Limitations and conclusion

- Labels are uncertain and can be affected by camera shake, occlusion or ordinary rapid motion.
- A short event can fall between the sampled frames.
- The same validation split supports model selection and comparison. Independent testing is a separate milestone.
- The four-epoch real-data baseline and Two-Stream validation comparison are complete. The longer reference schedule, controlled initialization and freezing comparisons, and independent testing are follow-up research.
