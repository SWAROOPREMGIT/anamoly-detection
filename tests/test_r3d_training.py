from dataclasses import replace

import pytest
import torch
from torch.utils.data import DataLoader, TensorDataset

from backend.r3d_checkpoint import read_checkpoint
from backend.r3d_data import SMOKE_SOURCE
from backend.train_r3d import EarlyStopping, run_epoch, train


def test_early_stopping_prefers_f1_then_loss():
    stopping = EarlyStopping()
    assert stopping.observe(1, 0.5, 0.7)
    assert stopping.observe(2, 0.6, 0.8)
    assert stopping.observe(3, 0.6, 0.75)
    assert not stopping.observe(4, 0.6, 0.75)
    assert not stopping.should_stop(2)
    assert not stopping.observe(5, 0.59, 0.3)
    assert stopping.should_stop(2)
    assert not stopping.should_stop(0)
    assert stopping.best_epoch == 3


def test_synthetic_smoke_writes_checkpoint_and_accumulates_final_group(smoke_run):
    root, _ = smoke_run
    best, last = (read_checkpoint(root / name) for name in ("best.pt", "last.pt"))
    assert best["checkpoint_id"] == last["checkpoint_id"]
    assert last["source"] == SMOKE_SOURCE
    assert last["epoch"] == last["scheduler_state"]["last_epoch"] == 1
    assert last["history"][0]["trainable_parameters"] == 1026
    assert {state["step"].item() for state in last["optimizer_state"]["state"].values()} == {1}


def test_resume_matches_continuous_training(smoke_run, tmp_path):
    root, config = smoke_run
    resumed_dir, continuous_dir = tmp_path / "resumed", tmp_path / "continuous"
    train(replace(config, epochs=2, run_dir=str(resumed_dir)), resume_path=root / "last.pt")
    train(replace(config, epochs=2, run_dir=str(continuous_dir)))
    resumed = read_checkpoint(resumed_dir / "last.pt")
    continuous = read_checkpoint(continuous_dir / "last.pt")
    assert resumed["epoch"] == resumed["scheduler_state"]["last_epoch"] == 2
    assert resumed["history"][-1]["validation"] == continuous["history"][-1]["validation"]
    assert {state["step"].item() for state in resumed["optimizer_state"]["state"].values()} == {2}
    for key, parameter in resumed["model_state"].items():
        torch.testing.assert_close(parameter, continuous["model_state"][key], rtol=0, atol=0)


def test_nonfinite_loss_is_rejected():
    class NonFinite(torch.nn.Module):
        def forward(self, clips):
            return torch.full((len(clips), 2), torch.nan)

    loader = DataLoader(TensorDataset(torch.zeros(1, 1), torch.zeros(1, dtype=torch.long)))
    with pytest.raises(FloatingPointError, match="Non-finite loss"):
        run_epoch(NonFinite(), loader, torch.device("cpu"), "validation")


def test_interrupted_best_publication_is_recovered(smoke_run, tmp_path, monkeypatch):
    from backend import train_r3d

    _, config = smoke_run
    directory = tmp_path / "interrupted"
    config = replace(config, run_dir=str(directory))

    def interrupt(_source, _target):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(train_r3d, "copy_checkpoint", interrupt)
        with pytest.raises(KeyboardInterrupt):
            train(config)
    last = directory / "last.pt"
    assert read_checkpoint(last)["epoch"] == 1
    assert not (directory / "best.pt").exists()
    train(replace(config, epochs=2), resume_path=last)
    state = read_checkpoint(last)
    assert state["epoch"] == 2
    assert read_checkpoint(directory / "best.pt")["epoch"] == state["early_stopping"]["best_epoch"]
