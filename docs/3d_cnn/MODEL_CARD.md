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
| Implementation evidence | Generated-input CPU and MPS training and inference, checkpoint resume and prediction export |
| RWF-2000 status | Full training, validation metrics and trained weights pending the authorized dataset |

## Intended use and limitations

Use this model to study temporal RGB features and compare models on the team's offline benchmark. Treat labels as dataset annotations and model scores as uncertain estimates. The prototype is scoped to academic evaluation. The inference contract concerns clips and carries no person identity or event timestamp.

Lighting, camera motion, occlusion, low resolution and energetic ordinary movement can cause errors. Uniform sampling may miss a brief event. A probability score can be high even when a clip is ambiguous or comes from a different camera distribution. Softmax scores have not been calibrated to any operational decision cost. Validation data influences the checkpoint choice, so use an independent held-out set for an unbiased estimate of generalization.

The preflight checks directory labels, file reads, input tensors and exact byte duplicates. Different encodings of the same footage and overlapping clips require review using source metadata. Use approved data and checkpoint storage. Share aggregated metrics and pseudonymous clip IDs with the project team.

## References

- Du Tran, Heng Wang, Lorenzo Torresani, Jamie Ray, Yann LeCun and Manohar Paluri, *A Closer Look at Spatiotemporal Convolutions for Action Recognition*, CVPR 2018. [CVF paper](https://openaccess.thecvf.com/content_cvpr_2018/html/Tran_A_Closer_Look_CVPR_2018_paper.html)
- Ming Cheng, Kunjing Cai and Ming Li, *RWF-2000: An Open Large Scale Video Database for Violence Detection*, ICPR 2020. [Paper](https://arxiv.org/abs/1911.05913)
- Torchvision 0.24 R3D-18 builder and Kinetics-400 weights. [Official documentation](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.video.r3d_18.html)
