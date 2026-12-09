# Viva questions for the R3D-18 module

1. **What problem does your module solve?** It predicts one binary dataset label for a short RGB clip. It uses the clip's appearance and temporal changes to estimate `NonFight` and `Fight` probabilities.
2. **How does a 3D CNN differ from a 2D CNN?** A 2D kernel spans height and width. A 3D kernel also spans neighboring frames, so it can learn a local change together with the visual pattern that changes.
3. **Explain the tensor shape.** `(B, 3, 16, 112, 112)` holds `B` clips with three RGB channels, 16 frames, a height of 112 and a width of 112. A single unbatched clip omits `B`.
4. **What does a residual block do?** It adds an input or projected input to the learned transformation. The skip connection gives gradients a shorter path through the network.
5. **Why start with pretrained weights?** Kinetics-400 initialization supplies features learned from a larger video task. The small benchmark can then reuse those features and adjust the deeper layers to its labels.
6. **How do the shared transforms relate to the official weights?** The mean and standard deviation match Kinetics-400. The team's baseline resizes directly to 112 × 112. Torchvision's reference uses a larger resize followed by a center crop. Our checkpoints record the exact transform used.
7. **Why use cross-entropy with logits?** PyTorch computes the log-softmax internally, then measures the negative log-probability of the correct class. At inference, softmax converts the two logits to probabilities.
8. **What happened in the warm-up and fine-tuning stages?** Initial epochs update only the binary head. Later epochs also update `layer4`. Earlier layers keep their learned weights and batch-normalization statistics.
9. **How is overfitting controlled?** Weight decay and dropout regularize the model. Training augmentation adds variation, and early stopping monitors validation Fight F1 with loss as a tie-breaker. Compare train and validation curves for a persistent gap.
10. **Why use F1 for checkpoint selection?** F1 penalizes low precision or low recall for the Fight class. Accuracy can hide the trade-off between missed positive clips and false positive predictions.
11. **How do you prevent leakage?** Use the supplied partitions, augment only training clips, and reject byte-identical videos spanning the splits. A stricter audit checks source IDs and near duplicates, since re-encoding changes the file hash.
12. **What is saved for resume?** The last completed epoch stores model weights, optimizer and scheduler state, AMP scaler state where used, early-stopping state, configuration, metrics and both split fingerprints.
13. **Why synchronize before measuring GPU latency?** The CPU returns from an accelerator launch before the queued work always finishes. Synchronization makes the timer include actual GPU completion. Warm-up helps account for one-time setup.
14. **What might cause a false positive?** Camera motion, low resolution, overlapping people and other fast movement can look similar to patterns learned from Fight clips. A score is uncertain and should be interpreted in the context of the benchmark.
15. **What was experimentally verified?** CPU and Apple M3 training and inference ran on generated data, with checkpoint recovery and exports tested. RWF-2000 validation metrics require the team's authorized dataset and completed training.
