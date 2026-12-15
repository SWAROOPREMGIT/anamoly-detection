import cv2
import numpy as np
import pytest
import torch

from backend.models.r3d_model import CLASS_NAMES
from backend.train_r3d import TrainConfig, train


@pytest.fixture(scope="session", autouse=True)
def limit_cpu_threads():
    previous = torch.get_num_threads()
    torch.set_num_threads(2)
    yield
    torch.set_num_threads(previous)


@pytest.fixture(scope="session")
def smoke_run(tmp_path_factory):
    run_dir = tmp_path_factory.mktemp("r3d-smoke")
    config = TrainConfig(run_dir=str(run_dir), synthetic=True, pretrained=False, epochs=1, batch_size=1,
                         accumulate=3, finetune="head", warmup_epochs=0, device="cpu", cpu_threads=2)
    train(config)
    return run_dir, config


@pytest.fixture
def tiny_rwf(tmp_path):
    """A generated layout and videos with distinct byte contents across splits."""
    root = tmp_path / "synthetic-rwf-layout"
    for split_index, split in enumerate(("train", "val")):
        for label, name in enumerate(CLASS_NAMES):
            directory = root / split / name
            directory.mkdir(parents=True)
            writer = cv2.VideoWriter(str(directory / "clip.avi"), cv2.CAP_OPENCV_MJPEG,
                                    cv2.VideoWriter_fourcc(*"MJPG"), 6.0, (48, 32))
            assert writer.isOpened(), "Generated AVI fixture requires the OpenCV MJPEG writer"
            try:
                for index in range(6):
                    color = 35 + 40 * split_index + 65 * label + index
                    frame = np.full((32, 48, 3), color, dtype=np.uint8)
                    cv2.rectangle(frame, (index, 10), (index + 9, 19), (15, 135, 220), -1)
                    writer.write(frame)
            finally:
                writer.release()
    return root
