# Fall Detection Experiment 1

## Change
Changed the candidate condition from:
sudden_movement OR horizontal_posture

to:
sudden_movement AND horizontal_posture

## Results

| Metric | Baseline | Experiment 1 |
|---|---:|---:|
| Accuracy | 82.00% | 82.00% |
| Precision | 76.67% | 100.00% |
| Recall | 92.00% | 64.00% |
| F1-score | 83.64% | 78.05% |
| False positives | 7 | 0 |
| False negatives | 2 | 9 |

## Conclusion
Experiment 1 eliminated false positives but introduced seven
additional missed falls. It did not improve overall performance.
The original production implementation was retained.
