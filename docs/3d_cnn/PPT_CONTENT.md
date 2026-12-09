# Slide-ready content for the final PPT

Abhijith · AJIET · VTU · Group 15

## 1. Problem and contribution

- Classify a short offline RGB clip as `NonFight` or `Fight`.
- Use motion across frames alongside scene appearance.
- Individual contribution covers R3D-18, training, checkpoint recovery, and inference benchmarking.

Speaker note. Explain that each clip has one dataset label. Short and ambiguous clips can be hard to classify reliably.

## 2. Data and methodology

- RWF-2000 uses 1,600 training and 400 held-out clips in its published 80/20 partition.
- The team uses the held-out partition for validation and checkpoint selection.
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

- Warm up the classifier for two epochs, then fine-tune `layer4`.
- Use raw logits with cross-entropy, AdamW and learning rate `10^-4`.
- Control overfitting with dropout `0.3`, weight decay, training augmentation, and early stopping.
- Select `best.pt` by validation Fight F1 and loss. Resume from `last.pt`.

Speaker note. Explain that a full model checkpoint includes the optimizer and learning-rate scheduler state and that a resume starts at the next completed epoch.

## 5. Controlled validation comparison

| Configuration | Accuracy | Fight precision | Fight recall | Fight F1 | AUC |
| --- | --- | --- | --- | --- | --- |
| Pretrained + `layer4` fine-tuning | Pending | Pending | Pending | Pending | Pending |
| Random initialization | Pending | Pending | Pending | Pending | Pending |
| Pretrained frozen backbone | Pending | Pending | Pending | Pending | Pending |
| Two-stream team model | Team result pending | Team result pending | Team result pending | Team result pending | Team result pending |

Speaker note. Control seed, batch settings and validation split. Fill this table using completed RWF-2000 runs. Add the training-history and confusion-matrix plots from the selected checkpoint when they are available.

## 6. Engineering verification and latency

- CPU smoke test verified pretrained initialization, training, resume and export.
- Apple M3 GPU smoke test verified a `layer4` update with AdamW.
- Synthetic FP32 forward median, batch 1, was **223.49 ms CPU** and **141.28 ms MPS** on this machine.
- Real-clip decoding time and RWF-2000 inference timing are pending.

Speaker note. The timing used five warm-ups and 25 measured passes with the same checkpoint and generated input. Describe the measurement as offline model-forward time.

## 7. Limitations and conclusion

- Labels are uncertain and can be affected by camera shake, occlusion or ordinary rapid motion.
- A short event can fall between the sampled frames.
- The same validation split supports model selection and comparison. Independent testing is a separate milestone.
- The implementation passed generated-input verification. The next research milestone is the authorized RWF-2000 evaluation and shared comparison.
