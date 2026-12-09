"""Train and resume an offline R3D-18 experiment at epoch boundaries."""

import argparse
import logging
import math
import time
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

import torch
from sklearn.metrics import precision_recall_fscore_support
from torch import nn
from tqdm import tqdm

from .models.r3d_model import (ARCHITECTURE, CLASS_TO_IDX, STAGES, ModelConfig, build_model,
                              class_probabilities, count_parameters, predicted_indices)
from .r3d_checkpoint import (FORMAT_VERSION, copy_checkpoint, lock_run, read_checkpoint,
                             write_checkpoint, write_json)
from .r3d_data import (RWF_SOURCE, SMOKE_SOURCE, audit_rwf, clip_loader,
                       preprocessing_metadata, synthetic_dataset)
from .r3d_runtime import DEVICE_CHOICES, autocast, execution_environment, place_model, seed_everything


logger = logging.getLogger(__name__)
DEFAULT_RUN_DIR = "artifacts/r3d18/baseline"
RESUME_OVERRIDES = {"epochs", "dataset_root", "run_dir", "device", "workers", "cpu_threads", "amp", "patience"}


@dataclass(frozen=True)
class TrainConfig:
    dataset_root: str = "data/RWF-2000"
    run_dir: str = DEFAULT_RUN_DIR
    synthetic: bool = False
    batch_size: int = 4
    epochs: int = 20
    learning_rate: float = 1e-4
    weight_decay: float = 1e-4
    optimizer: str = "adamw"
    scheduler: str = "plateau"
    pretrained: bool = True
    dropout: float = 0.3
    hidden_features: int = 0
    warmup_epochs: int = 2
    finetune: str = "layer4"
    patience: int = 5
    seed: int = 42
    workers: int = 0
    device: str = "auto"
    accumulate: int = 1
    grad_clip: float = 1.0
    amp: str = "auto"
    cpu_threads: int = 4

    def __post_init__(self):
        for name in ("batch_size", "epochs", "accumulate", "cpu_threads"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer")
        for name in ("warmup_epochs", "workers", "patience", "seed"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        for name in ("learning_rate", "weight_decay", "grad_clip"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and nonnegative")
        if self.learning_rate == 0 or self.seed >= 2**32 or type(self.synthetic) is not bool:
            raise ValueError("Use a positive learning rate, a 32-bit seed and a boolean synthetic flag")
        for name, options in {"optimizer": ("adamw", "sgd"), "scheduler": ("plateau", "none"),
                              "finetune": STAGES, "device": DEVICE_CHOICES, "amp": ("auto", "on", "off")}.items():
            if getattr(self, name) not in options:
                raise ValueError(f"{name} must be one of {options}")
        for name in ("dataset_root", "run_dir"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ValueError(f"{name} must be a nonempty path")
        self.model_config()

    def model_config(self) -> ModelConfig:
        return ModelConfig(pretrained=self.pretrained, dropout=self.dropout, hidden_features=self.hidden_features)


@dataclass
class EarlyStopping:
    best_epoch: int = 0
    best_f1: float = -1.0
    best_loss: float | None = None
    stale_epochs: int = 0

    def observe(self, epoch: int, f1: float, loss: float) -> bool:
        improved = self.best_loss is None or (f1, -loss) > (self.best_f1, -self.best_loss)
        if improved:
            self.best_epoch, self.best_f1, self.best_loss = epoch, f1, loss
            self.stale_epochs = 0
        else:
            self.stale_epochs += 1
        return improved

    def should_stop(self, patience: int) -> bool:
        return patience > 0 and self.stale_epochs >= patience


def run_epoch(model, loader, device, name, *, optimizer=None, scaler=None, accumulate=1, grad_clip=0.0):
    training = optimizer is not None
    model.train(training)
    loss_fn = nn.CrossEntropyLoss(reduction="sum")
    running_loss, correct, seen, group_samples = 0.0, 0, 0, 0
    targets, predictions = [], []
    if training:
        optimizer.zero_grad(set_to_none=True)
    with tqdm(loader, desc=name, unit="batch", leave=False) as progress:
        for batch_number, (clips, labels) in enumerate(progress, start=1):
            if labels.dtype != torch.long or labels.shape != (len(clips),) or ((labels < 0) | (labels > 1)).any():
                raise ValueError("Expected one long integer class index (0 or 1) for each clip")
            clips = clips.to(device, non_blocking=device.type == "cuda")
            labels = labels.to(device, non_blocking=device.type == "cuda")
            with torch.set_grad_enabled(training), autocast(device, scaler is not None and scaler.is_enabled()):
                logits = model(clips)
                loss = loss_fn(logits.float(), labels)
            loss_value = loss.item()
            if not math.isfinite(loss_value):
                raise FloatingPointError(f"Non-finite loss in {name}, batch {batch_number}")
            batch_samples = len(labels)
            seen += batch_samples
            if training:
                group_samples += batch_samples
                scaler.scale(loss).backward()
                if batch_number % accumulate == 0 or batch_number == len(loader):
                    scaler.unscale_(optimizer)
                    for parameter in model.parameters():
                        if parameter.grad is not None:
                            parameter.grad.div_(group_samples)
                    if grad_clip:
                        nn.utils.clip_grad_norm_(model.parameters(), grad_clip, error_if_nonfinite=not scaler.is_enabled())
                    scaler.step(optimizer)
                    scaler.update()
                    optimizer.zero_grad(set_to_none=True)
                    group_samples = 0
            pred = predicted_indices(class_probabilities(logits.detach()))
            correct += (pred == labels).sum().item()
            running_loss += loss_value
            if not training:
                targets.extend(labels.tolist())
                predictions.extend(pred.tolist())
            progress.set_postfix(loss=f"{running_loss / seen:.4f}", accuracy=f"{correct / seen:.3f}")
    if not seen:
        raise ValueError(f"No samples available for {name}")
    metrics = {"loss": running_loss / seen, "accuracy": correct / seen}
    if not training:
        precision, recall, f1, _ = precision_recall_fscore_support(targets, predictions, average="binary",
                                                                  zero_division=0)
        metrics.update(precision=float(precision), recall=float(recall), f1=float(f1))
    return metrics


def _load_data(config: TrainConfig):
    if config.synthetic:
        datasets = {split: synthetic_dataset(config.seed, split) for split in ("train", "val")}
        audit = {split: {"samples": len(dataset)} for split, dataset in datasets.items()}
        return datasets, audit, SMOKE_SOURCE
    datasets, audit = audit_rwf(Path(config.dataset_root))
    if audit["train"]["counts"] != {"NonFight": 800, "Fight": 800} or audit["val"]["counts"] != {"NonFight": 200, "Fight": 200}:
        logger.warning("Split counts differ from the expected 1,600 train and 400 validation clips: %s",
                       {split: info["counts"] for split, info in audit.items()})
    return datasets, audit, RWF_SOURCE


def _resume_state(config, directory, path, checkpoint, source, audit):
    last, best = directory / "last.pt", directory / "best.pt"
    if checkpoint is None:
        if any(item.exists() for item in (last, best, directory / "experiment.json")):
            raise FileExistsError(f"Run exists at {directory}. Use --resume or choose a new --run-dir.")
        return [], EarlyStopping(), uuid4().hex
    try:
        previous = checkpoint["training_config"]
        history = checkpoint["history"]
        stopping = EarlyStopping(**checkpoint["early_stopping"])
        run_id = checkpoint["run_id"]
        for key in ("optimizer_state", "scheduler_state", "scaler_state"):
            checkpoint[key]
    except (TypeError, KeyError) as exc:
        raise ValueError("The checkpoint lacks R3D-18 training resume state") from exc
    current = asdict(config)
    changed = sorted(key for key in current if key not in RESUME_OVERRIDES and previous.get(key) != current[key])
    if changed:
        raise ValueError(f"Cannot change these settings on resume: {', '.join(changed)}")
    if checkpoint["source"] != source or checkpoint.get("dataset_audit") != audit:
        raise ValueError("Dataset source or split contents changed since the checkpoint")
    if config.epochs <= checkpoint["epoch"] or len(history) != checkpoint["epoch"]:
        raise ValueError(f"A consistent epoch history and --epochs greater than {checkpoint['epoch']} are required")
    if stopping.should_stop(config.patience) and (checkpoint["epoch"] > config.warmup_epochs or config.finetune == "head"):
        raise ValueError("Run reached early stopping. Increase --patience or use --patience 0 to resume.")
    if last.exists() and path.resolve() != last:
        raise FileExistsError(f"Resume {last} in place or choose a new --run-dir")
    if directory != path.parent and (directory / "experiment.json").exists():
        raise FileExistsError(f"Run already exists at {directory}. Choose a new --run-dir.")
    if directory != path.parent and best.exists() and read_checkpoint(best).get("run_id") != run_id:
        raise FileExistsError(f"Run already exists at {directory}. Choose a new --run-dir.")
    if stopping.best_epoch == checkpoint["epoch"]:
        if directory == path.parent:
            copy_checkpoint(path, best)
        else:
            write_checkpoint(best, checkpoint)
    else:
        companion = path.parent / "best.pt"
        previous_best = read_checkpoint(companion)
        if previous_best.get("run_id") != run_id or previous_best["epoch"] != stopping.best_epoch:
            raise ValueError("The companion best.pt belongs to another run or epoch")
        if directory != path.parent:
            write_checkpoint(best, previous_best)
    return list(history), stopping, run_id


def _save_epoch(config, directory, model, optimizer, scheduler, scaler, history, stopping,
                run_id, source, audit, improved, status):
    row = history[-1]
    checkpoint_id = uuid4().hex
    checkpoint = {
        "format_version": FORMAT_VERSION, "architecture": ARCHITECTURE,
        "class_to_idx": CLASS_TO_IDX, "preprocessing": preprocessing_metadata(),
        "model_config": asdict(model.config), "training_config": asdict(config),
        "model_state": model.state_dict(), "optimizer_state": optimizer.state_dict(),
        "scheduler_state": scheduler.state_dict() if scheduler else None, "scaler_state": scaler.state_dict(),
        "epoch": row["epoch"], "checkpoint_id": checkpoint_id, "run_id": run_id,
        "source": source, "dataset_audit": audit, "history": history, "metrics": row,
        "early_stopping": asdict(stopping),
    }
    last, best = directory / "last.pt", directory / "best.pt"
    write_checkpoint(last, checkpoint)
    if improved:
        copy_checkpoint(last, best)
    write_json(directory / "experiment.json", {
        "run_id": run_id, "source": source, "config": asdict(config), "dataset_audit": audit,
        "environment": row["environment"], "status": status, "epochs_completed": row["epoch"],
        "training_seconds": sum(item["seconds"] for item in history), "history": history,
        "best_metrics": history[stopping.best_epoch - 1], "best_checkpoint": best.name,
        "last_checkpoint": last.name, "last_checkpoint_id": checkpoint_id,
    })


def train(config: TrainConfig, *, resume_path: Path | None = None):
    directory = Path(config.run_dir).expanduser().resolve()
    resume_path = resume_path.expanduser().resolve() if resume_path else None
    torch.set_num_threads(config.cpu_threads)
    seed_everything(config.seed)
    with lock_run(directory):
        checkpoint = read_checkpoint(resume_path) if resume_path is not None else None
        datasets, audit, source = _load_data(config)
        history, stopping, run_id = _resume_state(config, directory, resume_path, checkpoint, source, audit)
        model = build_model(config.model_config(), stage=config.finetune, load_pretrained=checkpoint is None)
        if checkpoint is not None:
            model.load_state_dict(checkpoint["model_state"], strict=True)
        device = place_model(model, config.device, training=True)
        environment = execution_environment(device)
        use_amp = device.type == "cuda" and config.amp != "off" and torch.amp.autocast_mode.is_autocast_available("cuda")
        if config.amp == "on" and not use_amp:
            raise ValueError("--amp on requires a CUDA device with autocast support")
        environment["precision"] = "cuda_amp_fp16" if use_amp else "float32"
        logger.info("%s on %s, %s, %s total parameters", source, device, environment["precision"],
                    count_parameters(model)["total"])
        optimizer = (torch.optim.AdamW(model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay)
                     if config.optimizer == "adamw" else torch.optim.SGD(model.parameters(), lr=config.learning_rate,
                                                                          weight_decay=config.weight_decay, momentum=0.9))
        scheduler = (torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode="min", factor=0.5, patience=2)
                     if config.scheduler == "plateau" else None)
        scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
        if checkpoint is not None:
            optimizer.load_state_dict(checkpoint["optimizer_state"])
            if scheduler:
                scheduler.load_state_dict(checkpoint["scheduler_state"])
            if use_amp and checkpoint["scaler_state"]:
                scaler.load_state_dict(checkpoint["scaler_state"])
            del checkpoint

        for epoch in range(len(history) + 1, config.epochs + 1):
            start = time.perf_counter()
            seed = config.seed + epoch
            seed_everything(seed)
            stage = "head" if epoch <= config.warmup_epochs else config.finetune
            model.set_stage(stage)
            if history and history[-1]["stage"] != stage:
                stopping.stale_epochs = 0
            train_loader = clip_loader(datasets["train"], batch_size=config.batch_size, workers=config.workers,
                                       shuffle=True, seed=seed, pin_memory=device.type == "cuda")
            val_loader = clip_loader(datasets["val"], batch_size=config.batch_size, workers=config.workers,
                                     shuffle=False, seed=seed, pin_memory=device.type == "cuda")
            learning_rate = optimizer.param_groups[0]["lr"]
            training_metrics = run_epoch(model, train_loader, device, f"Train {epoch}", optimizer=optimizer,
                                         scaler=scaler, accumulate=config.accumulate, grad_clip=config.grad_clip)
            validation = run_epoch(model, val_loader, device, f"Validate {epoch}")
            if scheduler:
                scheduler.step(validation["loss"])
            improved = stopping.observe(epoch, validation["f1"], validation["loss"])
            eligible = epoch > config.warmup_epochs or config.finetune == "head"
            stop = eligible and stopping.should_stop(config.patience)
            history.append({"epoch": epoch, "stage": stage, "learning_rate": learning_rate,
                            "next_learning_rate": optimizer.param_groups[0]["lr"],
                            "train": training_metrics, "validation": validation,
                            "environment": environment, "trainable_parameters": count_parameters(model)["trainable"],
                            "seconds": time.perf_counter() - start})
            status = "early_stopped" if stop else "completed" if epoch == config.epochs else "in_progress"
            _save_epoch(config, directory, model, optimizer, scheduler, scaler, history, stopping,
                        run_id, source, audit, improved, status)
            logger.info("Epoch %d/%d (%s), train loss %.4f, val loss %.4f, val F1 %.4f%s", epoch, config.epochs,
                        stage, training_metrics["loss"], validation["loss"], validation["f1"],
                        " [best]" if improved else "")
            if stop:
                break
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__, argument_default=argparse.SUPPRESS)
    parser.add_argument("--config", type=Path, help="Path to the training TOML file")
    parser.add_argument("--resume", type=Path, help="Continue from a completed epoch checkpoint")
    parser.add_argument("--dataset-root", help="Authorized RWF-2000 directory with train/ and val/")
    parser.add_argument("--run-dir", help="Directory for best.pt, last.pt and experiment.json")
    parser.add_argument("--synthetic", action=argparse.BooleanOptionalAction, help="Run on generated RGB tensors")
    parser.add_argument("--pretrained", action=argparse.BooleanOptionalAction, help="Initialize with Kinetics-400 weights")
    for option in ("batch-size", "epochs", "hidden-features", "warmup-epochs", "patience", "seed", "workers",
                   "accumulate", "cpu-threads"):
        parser.add_argument(f"--{option}", type=int)
    parser.add_argument("--learning-rate", "--lr", type=float)
    parser.add_argument("--weight-decay", type=float)
    parser.add_argument("--dropout", type=float)
    parser.add_argument("--grad-clip", type=float)
    parser.add_argument("--finetune", choices=STAGES)
    parser.add_argument("--device", choices=DEVICE_CHOICES)
    parser.add_argument("--optimizer", choices=("adamw", "sgd"))
    parser.add_argument("--scheduler", choices=("plateau", "none"))
    parser.add_argument("--amp", choices=("auto", "on", "off"))
    options = vars(parser.parse_args())
    config_path, resume_path = options.pop("config", None), options.pop("resume", None)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        settings = dict(read_checkpoint(resume_path.expanduser())["training_config"]) if resume_path else {}
        if resume_path is not None:
            settings["run_dir"] = str(resume_path.expanduser().resolve().parent)
        if config_path is not None:
            with config_path.open("rb") as file:
                settings.update(tomllib.load(file))
        settings.update(options)
        if settings.get("synthetic") and resume_path is None:
            settings.setdefault("run_dir", "artifacts/r3d18/smoke")
            settings.setdefault("pretrained", False)
        config = TrainConfig(**settings)
        train(config, resume_path=resume_path)
    except KeyboardInterrupt:
        parser.exit(130, "Training interrupted. Resume from last.pt if an epoch finished saving.\n")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, FloatingPointError) as exc:
        parser.exit(1, f"Training failed: {exc}\n")


if __name__ == "__main__":
    main()
