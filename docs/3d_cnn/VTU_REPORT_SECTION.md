# RGB video classification using R3D-18

Individual contribution by Abhijith, Group 15, AJ Institute of Engineering and Technology, affiliated with Visvesvaraya Technological University.

## Problem and objective

This module assigns one binary label to a short RGB video clip for the team's offline anomaly detection study. A single image describes appearance at one instant. Adjacent frames give the classifier motion information that helps distinguish clips with similar individual frames. The objective is to implement and assess transfer learning with an 18-layer 3D residual network on the authorized RWF-2000 benchmark.

## Dataset and preprocessing

RWF-2000 contains 2,000 annotated video clips. The original authors describe an 80/20 partition. The team loader names the two supplied folders `train` and `val` and maps `NonFight` to 0 and `Fight` to 1. We use the validation partition to select checkpoints and compare experimental configurations. The dataset audit checks labels by folder, decoding, the input tensor contract, and exact byte duplicates across splits. [Cheng et al., ICPR 2020](https://arxiv.org/abs/1911.05913)

The shared input pipeline decodes each clip, chooses 16 uniformly spaced frames, resizes to 112 × 112, and normalizes the RGB values using Kinetics-400 statistics. The model receives a tensor of shape `(B, 3, 16, 112, 112)`, where `B` is the number of clips. Training uses consistent spatial and brightness augmentations across a clip. Validation uses deterministic preprocessing. The direct square resize differs from torchvision's resize-and-center-crop geometry. Each checkpoint records the geometry used in this project. [Torchvision R3D-18 documentation](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.video.r3d_18.html)

## Model architecture

A 2D convolution moves a filter over height and width. A 3D convolution also moves along the frame dimension, so one feature can respond to a local pattern of change over time. The R3D-18 stem and four residual stages learn a hierarchy of these spatiotemporal features. Skip connections carry the input of a block forward, making it easier to propagate gradients. Global average pooling reduces the feature volume to a 512-element vector. A dropout layer and binary linear layer produce two scores, or logits. The default binary architecture has 33,167,298 trainable and frozen parameters in total. [Tran et al., CVPR 2018](https://openaccess.thecvf.com/content_cvpr_2018/html/Tran_A_Closer_Look_CVPR_2018_paper.html)

The backbone uses Kinetics-400 initialization so training starts with video features learned from a larger dataset. The first two epochs train the newly initialized classifier. Then `layer4` and the classifier update together. Earlier blocks keep their weights and running batch-normalization statistics. This limits the number of trainable weights while allowing the deepest features to adapt.

## Training and experimental design

Cross-entropy computes the negative log-probability of the labeled class from the logits. Backpropagation computes the derivative with respect to each trainable parameter. AdamW uses those gradients to update the weights while decaying their magnitude. The initial learning rate and weight decay are both `10^-4`, with dropout `0.3`, up to 20 epochs, and early-stopping patience 5. The learning-rate scheduler reduces the step size when validation loss stops improving. Gradient accumulation supports smaller batches where device memory is limited. [PyTorch cross-entropy documentation](https://docs.pytorch.org/docs/2.9/generated/torch.nn.CrossEntropyLoss.html)

The controlled comparison starts with the pretrained baseline. Follow-up runs vary initialization or backbone freezing while holding seed, partition, preprocessing and other training settings fixed. The best checkpoint is the epoch with the highest Fight F1, with lower validation loss breaking a tie. Logs store the configuration, data fingerprint, seed, hardware, durations and scores. The saved validation predictions provide the common input for the later two-stream comparison.

## Evaluation and results

Accuracy gives the fraction of correct predictions. Fight precision measures how often a predicted Fight matches the dataset label. Fight recall measures how many Fight clips are detected. Fight F1 is the harmonic mean of precision and recall. A confusion matrix shows correct and incorrect counts for both labels. The ROC curve tracks the trade-off between detection and false positives across thresholds, and AUC summarizes ranking quality. Training and validation curves are used to inspect overfitting and learning-rate changes.

| Evidence | Result |
| --- | --- |
| Generated-input engineering checks | Pretrained CPU training and resume completed. A pretrained `layer4` fine-tuning epoch completed on the Apple M3 GPU. |
| Authorized RWF-2000 validation accuracy, precision, recall, F1 and AUC | Pending the team's dataset and completed runs. |
| R3D-18 versus two-stream comparison | Pending predictions against the same validation manifest. |
| Real-video inference latency and throughput | Pending the trained RWF-2000 checkpoint and authorized validation clips. |

The local timing experiment used one synthetic clip per batch, five warm-up runs and 25 measured forward passes. With the same checkpoint, float32 median latency was 223.49 ms on the CPU and 141.28 ms on the Apple M3 GPU. The timer covers model-forward execution. The experiment reports no real-video decoding or deployment latency.

## Discussion and conclusion

Fast ordinary movements, camera motion, occlusion and short events between sampled frames can cause classification errors. The validation data also influences model selection, so generalization needs a separate held-out evaluation. Use the prediction scores for offline research comparisons and interpret differences alongside the confusion matrix and dataset provenance.

The implementation demonstrates training, checkpoint recovery, offline inference and reproducible export with generated inputs. The trained-model milestone requires the authorized benchmark, the controlled validation comparisons and measured performance on real benchmark clips.
