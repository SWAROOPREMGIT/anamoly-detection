import pytest
import torch
from torchvision.models.video import r3d_18

from backend.models import r3d_model
from backend.models.r3d_model import (CLASS_TO_IDX, CLIP_SHAPE, KINETICS_WEIGHTS, ModelConfig,
                                     build_model, count_parameters)


def test_weight_selection_and_configurable_head(monkeypatch):
    requested_weights = []

    def build_without_download(*, weights):
        requested_weights.append(weights)
        return r3d_18(weights=None)

    monkeypatch.setattr(r3d_model, "r3d_18", build_without_download)
    model = build_model(ModelConfig(dropout=0.25, hidden_features=32), stage="head")
    build_model(ModelConfig(pretrained=False))
    assert requested_weights == [KINETICS_WEIGHTS, None]
    assert model.network.fc[0].out_features == 32
    assert model.network.fc[2].p == 0.25
    assert model.network.fc[-1].out_features == 2
    assert CLASS_TO_IDX == {"NonFight": 0, "Fight": 1}


def test_cpu_forward_backward_and_optimizer_update():
    torch.manual_seed(12)
    model = build_model(ModelConfig(pretrained=False), stage="head")
    assert count_parameters(model) == {"total": 33_167_298, "trainable": 1026}
    model.set_stage("layer4")
    model.train()
    assert not model.network.stem.training
    assert model.network.layer4.training
    optimizer = torch.optim.SGD(model.parameters(), lr=0.01)
    before = model.network.fc[-1].weight.detach().clone()
    frozen_stats = model.network.stem[1].running_mean.clone()
    output = model(torch.randn(1, *CLIP_SHAPE))
    assert output.shape == (1, 2)
    assert torch.isfinite(output).all()
    torch.nn.functional.cross_entropy(output, torch.tensor([1])).backward()
    assert model.network.stem[0].weight.grad is None
    assert torch.equal(model.network.stem[1].running_mean, frozen_stats)
    assert model.network.layer4[0].conv1[0].weight.grad is not None
    optimizer.step()
    assert not torch.equal(model.network.fc[-1].weight, before)


@pytest.mark.parametrize(("clip", "error"), [
    ([], TypeError), (torch.zeros(1, 16, 3, 112, 112), ValueError),
    (torch.zeros(0, *CLIP_SHAPE), ValueError), (torch.zeros(1, *CLIP_SHAPE, dtype=torch.uint8), TypeError),
])
def test_input_validation(clip, error):
    with pytest.raises(error):
        r3d_model.validate_batch(clip)


@pytest.mark.parametrize("name", ["mps", "cuda"])
def test_accelerator_training_probe(name):
    from backend.r3d_runtime import place_model

    available = torch.backends.mps.is_available() if name == "mps" else torch.cuda.is_available()
    if not available:
        pytest.skip(f"{name} is unavailable in this session")
    model = build_model(ModelConfig(pretrained=False), stage="layer4")
    trained_device = place_model(model, name, training=True)
    assert trained_device.type == name
    assert next(model.parameters()).device.type == name
    assert all(parameter.grad is None for parameter in model.parameters())
