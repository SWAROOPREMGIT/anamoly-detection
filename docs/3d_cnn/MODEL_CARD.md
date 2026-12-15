# Model card for R3D-18

| Property | Description |
| --- | --- |
| Author | Abhijith, Group 15 · AJIET (VTU) |
| Task | Offline binary clip classification for the authorized RWF-2000 academic benchmark |
| Architecture | Torchvision 18-layer 3D ResNet with a configurable binary head |
| Initialization | Official Kinetics-400 video weights by default. Random initialization is available for the controlled comparison. |
| Input | Normalized 16-frame RGB clip, `float32`, `(3, 16, 112, 112)` |
| Output | Clip-level `NonFight` and `Fight` logits. Inference returns softmax probabilities and the selected label. |
| Decision rule | Fight probability at least 0.5, matching the shared evaluator |
| Implementation evidence | Generated-input CPU and MPS tests and a four-epoch real-data run on Apple M3 |
| RWF-2000 status | Selected epoch 4 of 4 completed epochs. 83.75% validation accuracy and 82.94% Fight F1 across 400 clips. |

## Intended use and limitations

Use this model to study temporal RGB features and compare models on the team's offline benchmark. Treat labels as dataset annotations and model scores as uncertain estimates. The prototype is scoped to academic evaluation. The inference contract concerns clips and carries no person identity or event timestamp. [Measured results](RWF2000_RESULTS.md) · [Team handoff](HANDOFF.md)

Lighting, camera motion, occlusion, low resolution and energetic ordinary movement can cause errors. Uniform sampling may miss a brief event. A probability score can be high even when a clip is ambiguous or comes from a different camera distribution. Softmax scores have not been calibrated to any operational decision cost. Validation data influences the checkpoint choice, so use an independent held-out set for an unbiased estimate of generalization.

The preflight checks directory labels, file reads, input tensors and exact byte duplicates. The approved training view excludes six byte-identical validation overlaps. Different encodings and overlapping source footage require source-level review. Use approved data and checkpoint storage. Share aggregated metrics and pseudonymous clip IDs with the project team. [Dataset audit](RWF2000_DATA_AUDIT.md)

## References

- Du Tran, Heng Wang, Lorenzo Torresani, Jamie Ray, Yann LeCun and Manohar Paluri, *A Closer Look at Spatiotemporal Convolutions for Action Recognition*, CVPR 2018. [CVF paper](https://openaccess.thecvf.com/content_cvpr_2018/html/Tran_A_Closer_Look_CVPR_2018_paper.html)
- Ming Cheng, Kunjing Cai and Ming Li, *RWF-2000: An Open Large Scale Video Database for Violence Detection*, ICPR 2020. [Paper](https://arxiv.org/abs/1911.05913)
- Torchvision 0.24 R3D-18 builder and Kinetics-400 weights. [Official documentation](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.video.r3d_18.html)
