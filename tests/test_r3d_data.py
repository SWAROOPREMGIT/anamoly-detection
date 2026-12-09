import shutil

import pytest
import torch
from torchvision.models.video import R3D_18_Weights

from backend.models.r3d_model import CLIP_SHAPE
from backend.r3d_data import audit_rwf, clip_loader, preprocessing_metadata, rwf_dataset, verified_validation_dataset
from src.preprocess import preprocess_clip, read_video


def test_shared_rgb_contract_and_unaugmented_validation(tiny_rwf):
    datasets, audit = audit_rwf(tiny_rwf)
    train, val = datasets["train"], datasets["val"]
    clip, label = val[1]
    assert train.train and not val.train
    assert label == 1 and type(label) is int
    assert clip.shape == CLIP_SHAPE and clip.dtype == torch.float32
    torch.testing.assert_close(clip, torch.from_numpy(preprocess_clip(read_video(val.samples[1][0]))))
    torch.testing.assert_close(clip, val[1][0], rtol=0, atol=0)
    assert audit["val"]["counts"] == {"NonFight": 1, "Fight": 1}
    assert len(verified_validation_dataset(tiny_rwf, audit["val"])) == 2
    transform = R3D_18_Weights.DEFAULT.transforms()
    assert preprocessing_metadata()["mean"] == list(transform.mean)
    assert preprocessing_metadata()["std"] == list(transform.std)


def test_spawned_loader_batches_clips_and_integer_labels(tiny_rwf):
    val = rwf_dataset(tiny_rwf, "val")
    loader = clip_loader(val, batch_size=2, workers=1, shuffle=False, pin_memory=False, seed=42)
    clips, labels = next(iter(loader))
    assert clips.shape == (2, *CLIP_SHAPE)
    assert labels.dtype == torch.long and labels.tolist() == [0, 1]


def test_cross_split_duplicate_is_rejected(tiny_rwf):
    shutil.copyfile(tiny_rwf / "train/Fight/clip.avi", tiny_rwf / "val/Fight/duplicate.avi")
    with pytest.raises(ValueError, match="Exact duplicate across splits"):
        audit_rwf(tiny_rwf)


def test_missing_class_directory_is_rejected(tiny_rwf):
    (tiny_rwf / "val/Fight").rename(tiny_rwf / "val/WrongLabel")
    with pytest.raises(FileNotFoundError, match="Missing RWF-2000 class folder"):
        rwf_dataset(tiny_rwf, "val")


def test_unreadable_clip_is_rejected(tiny_rwf):
    (tiny_rwf / "train/NonFight/clip.avi").write_bytes(b"")
    with pytest.raises(ValueError, match="Invalid decoded clip"):
        audit_rwf(tiny_rwf)
