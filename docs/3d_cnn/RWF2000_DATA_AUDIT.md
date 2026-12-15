# RWF-2000 dataset audit

The team's extracted copy matched the archive inventory and file sizes for 2,000 AVI clips and 2,000 optical-flow NPY files. Every RGB basename had a flow-cache counterpart in the same partition and class. A sampled flow entry was float16 with shape `(2, 16, 112, 112)`. R3D-18 uses the RGB videos.

| Partition | Supplied NonFight | Supplied Fight | Approved view NonFight | Approved view Fight |
| --- | ---: | ---: | ---: | ---: |
| Train | 800 | 800 | 794 | 800 |
| Validation | 200 | 200 | 200 | 200 |

The existing loader rejected the original copy because six NonFight training clips each had a byte-identical validation counterpart. SHA-256 checks confirmed that all 12 files also match their counterparts inside Akshay's archive. The scan found five other same-label duplicate copies within training and no contradictory labels among exact matches. The approved view excludes the six overlapping training copies and retains the other 1,594 training clips. It keeps all 400 validation files and their paths. The original folders and archive remain in place.

The loader decoded all 1,600 original training clips before rejecting the first cross-split match. A separate validation pass decoded all 400 validation clips. The deterministic clip contract was float32 RGB `(3, 16, 112, 112)` with Kinetics-400 normalization. The training preflight checks the linked view with the same shape, range and duplicate checks before any epochs.

## Manifest fingerprints

| Manifest | SHA-256 |
| --- | --- |
| Original train | `bc46a4f836bf49c7d28068b3b4a607f676ebca9425640763d8013dd3729d960e` |
| Approved train | `095b5a91d6724fa10d57ef03ccecda2aebd0ae9a134733d38a881dc9247c6924` |
| Original and approved validation | `eac8f28def37d130724106a7711d619041ac69cdef4ecf6bde6c761be04aa317` |

The digest streams one newline-terminated JSON array per file in the shared loader's ordering. Each array contains the split-relative POSIX path, integer label, and hex SHA-256 of the video bytes. Exact hashing cannot catch re-encoded copies, shared camera footage, or annotation errors. The supplied validation split is used for checkpoint selection and model comparison.

## Reproduce the approved view

From the repository root, with the R3D environment active and `RWF_DATASET_DIR` set to the original team copy:

```bash
export RWF_VIEW="$PWD/artifacts/r3d18/evaluation-view"
python -m docs.3d_cnn.prepare_evaluation_data \
  --dataset-root "$RWF_DATASET_DIR" --out-dir "$RWF_VIEW"
```

The helper verifies the source and derived fingerprints. It creates RGB symlinks in a new directory and leaves the supplied RGB and flow files in their existing partitions. If the team provides a corrected release with different fingerprints, have Akshay record the new manifests and use the standard `backend.r3d_data` audit for that release.
